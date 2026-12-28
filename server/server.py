import os
import time
import threading
from uuid import uuid4
import grpc
from concurrent import futures
import cv2
import numpy as np
import server_pb2
import server_pb2_grpc
import re
from datetime import datetime
import easyocr
from ultralytics import YOLO
import pymongo
import torch

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
# Timeouts curtos: se o banco estiver fora, o vídeo não trava esperando
mongo_client = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=1500, connectTimeoutMS=1500)
db = mongo_client["SistemaPlacas"]
collection = db["registros"]
MONGO_RETRY_INTERVAL = 30  # segundos sem tentar de novo após uma falha
_mongo_down_since = None
def save_to_mongo(documento):
    """Grava no banco; se ele estiver fora, pula as tentativas por um tempo."""
    global _mongo_down_since
    if _mongo_down_since and time.time() - _mongo_down_since < MONGO_RETRY_INTERVAL:
        return False
    try:
        collection.insert_one(documento)
        if _mongo_down_since:
            print("MongoDB voltou a responder.")
        _mongo_down_since = None
        return True
    except pymongo.errors.PyMongoError as e:
        if not _mongo_down_since:
            print(f"MongoDB indisponível, placas não serão gravadas por {MONGO_RETRY_INTERVAL}s: {e.__class__.__name__}")
        _mongo_down_since = time.time()
        return False

plates_folder = 'plates'
full_images_folder = 'full_images'
os.makedirs(plates_folder, exist_ok=True)
os.makedirs(full_images_folder, exist_ok=True)

reader = easyocr.Reader(['pt'], gpu=torch.cuda.is_available())

def is_traditional_plate(text):
    return bool(re.fullmatch(r'[A-Z]{3}[0-9]{4}', text))
def is_mercosul_plate(text):
    return bool(re.fullmatch(r'[A-Z]{3}[0-9]{1}[A-Z]{1}[0-9]{2}', text))
# Posições esperadas: L = letra, N = número
PLATE_FORMATS = {
    "Tradicional": ("LLLNNNN", is_traditional_plate),
    "Mercosul": ("LLLNLNN", is_mercosul_plate),
}
similarNumbers = {'B':'8','G':'6','I':'1','O':'0','S':'5','Z':'2','A':'4','D':'0'}
similarLetters = {'8':'B','6':'G','1':'I','0':'O','5':'S','2':'Z','4':'A'}
CORRECTION_MIN_CONFIDENCE = 0.8
def correct_by_pattern(text, pattern):
    """Troca caracteres parecidos somente onde o formato exige letra ou número."""
    if len(text) != len(pattern):
        return None
    out = []
    for char, kind in zip(text, pattern):
        if kind == 'L' and char.isdigit():
            char = similarLetters.get(char, char)
        elif kind == 'N' and char.isalpha():
            char = similarNumbers.get(char, char)
        out.append(char)
    return ''.join(out)
def validate_plate(text, confidence):
    """Retorna {"plate", "type"} para uma placa válida, ou None se inválida/ambígua.
    1) Texto já válido é mantido como está.
    2) Senão, tenta corrigir por posição (só com confiança suficiente).
    3) Revalida; se mais de um formato gerar candidatos diferentes, descarta."""
    for plate_type, (_, check) in PLATE_FORMATS.items():
        if check(text):
            return {"plate": text, "type": plate_type}
    if confidence < CORRECTION_MIN_CONFIDENCE:
        return None
    candidates = {}  # placa corrigida -> (tipo, número de trocas)
    for plate_type, (pattern, check) in PLATE_FORMATS.items():
        fixed = correct_by_pattern(text, pattern)
        if fixed and check(fixed):
            edits = sum(1 for a, b in zip(text, fixed) if a != b)
            candidates[fixed] = (plate_type, edits)
    if not candidates:
        return None
    fewest = min(edits for _, edits in candidates.values())
    best = [(plate, t) for plate, (t, edits) in candidates.items() if edits == fewest]
    if len(best) != 1:
        return None  # empate entre formatos: ambíguo, descarta
    return {"plate": best[0][0], "type": best[0][1]}
def enhance_image(image):
    return cv2.normalize(image, None, 0, 255, cv2.NORM_MINMAX)

def filter_plates(result):
    """Escolhe, entre os textos lidos, a placa válida com maior confiança do OCR."""
    best = None
    for item in result:
        text = ''.join(filter(str.isalnum, item[1])).upper()
        confidence = float(item[2])
        plate_data = validate_plate(text, confidence)
        if plate_data and (best is None or confidence > best["confidence"]):
            best = {**plate_data, "confidence": confidence}
    return best
def np_image_to_bytes(image):
    _, buffer = cv2.imencode('.jpg', image, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    return buffer.tobytes()

def save_plate_image(image, label, img_index):
    filename = f"{plates_folder}/{label}_{img_index}.jpg"
    cv2.imwrite(filename, image)
    return filename

def save_full_image(image, label, img_index):
    filename = f"{full_images_folder}/full_image_{label}_{img_index}.jpg"
    cv2.imwrite(filename, image)
    return filename

model_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'best.pt')
model = YOLO(model_path)

# Intervalo mínimo (s) entre registros da mesma placa no banco e em disco
MIN_SAVE_INTERVAL = 5
_recent_plates = {}  # placa -> (instante, caminho_placa, caminho_imagem_completa)
_recent_lock = threading.Lock()
def should_save(plate):
    """True se a placa não foi registrada nos últimos MIN_SAVE_INTERVAL segundos.
    Também devolve os caminhos do último registro, para reaproveitar na resposta."""
    now = time.time()
    with _recent_lock:
        for key in [k for k, v in _recent_plates.items() if now - v[0] > MIN_SAVE_INTERVAL]:
            del _recent_plates[key]
        last = _recent_plates.get(plate)
        if last is None:
            _recent_plates[plate] = (now, "", "")  # reserva, evita corrida entre threads
            return True, "", ""
        return False, last[1], last[2]
def remember_paths(plate, plate_folder, full_image_folder):
    with _recent_lock:
        if plate in _recent_plates:
            _recent_plates[plate] = (_recent_plates[plate][0], plate_folder, full_image_folder)
def empty_response(plate_type="Nenhuma"):
    return server_pb2.PlateResponse(
        characters="", plate_type=plate_type, plate_folder="", full_image_folder="",
        plate_image=b"", full_image=b"", timestamp=""
    )
class PlateDatector(server_pb2_grpc.PlateDatectorServicer):
    def StreamFrames(self, request_iterator, context):
        for frame in request_iterator:
            try:
                image_data = np.frombuffer(frame.image, np.uint8)
                image = cv2.imdecode(image_data, cv2.IMREAD_COLOR) if image_data.size else None
                if image is None:
                    print("Frame inválido ou corrompido, ignorado.")
                    yield empty_response()
                    continue
                roi_image = enhance_image(image)
                plate_detected = False
                plate_type = "Nenhuma"
                plate_characters = ""
                plate_folder = ""
                full_image_folder = ""
                roi = None
                detections = model(roi_image, verbose=False)
                height, width = roi_image.shape[:2]
                for box in detections[0].boxes:
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    x1, y1 = max(x1, 0), max(y1, 0)
                    x2, y2 = min(x2, width), min(y2, height)
                    if x2 <= x1 or y2 <= y1:
                        continue
                    box_roi = roi_image[y1:y2, x1:x2]
                    result = reader.readtext(box_roi, detail=1)
                    plate_data = filter_plates(result)
                    if plate_data:
                        roi = box_roi
                        plate_detected = True
                        plate_type = plate_data['type']
                        plate_characters = plate_data['plate']
                        save_now, plate_folder, full_image_folder = should_save(plate_characters)
                        if save_now:
                            timestamp_obj = datetime.now()
                            img_index = uuid4().hex
                            plate_folder = save_plate_image(roi, plate_characters, img_index)
                            full_image_folder = save_full_image(image, plate_characters, img_index)
                            remember_paths(plate_characters, plate_folder, full_image_folder)
                            documento = {
                                "placa": plate_characters,
                                "tipo": plate_type,
                                "data_hora": timestamp_obj,
                                "caminho_imagem_placa": plate_folder,
                                "caminho_imagem_completa": full_image_folder,
                                "confianca_ocr": plate_data['confidence']
                            }
                            if save_to_mongo(documento):
                                print(f"Placa {plate_characters} salva no banco com ID: {documento['_id']}")
                        break
                full_image_bytes = np_image_to_bytes(image)
                plate_image_bytes = np_image_to_bytes(roi) if (plate_detected and roi is not None) else b''
                yield server_pb2.PlateResponse(
                    characters=plate_characters,
                    plate_type=plate_type,
                    plate_folder=plate_folder,
                    full_image_folder=full_image_folder,
                    plate_image=plate_image_bytes,
                    full_image=full_image_bytes,
                    timestamp=datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
                )
            except Exception as e:
                print(f"Erro no servidor: {e}")
                context.set_details(str(e))
                context.set_code(grpc.StatusCode.INTERNAL)
                yield empty_response("Erro")
def serve():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    server_pb2_grpc.add_PlateDatectorServicer_to_server(PlateDatector(), server)
    server.add_insecure_port('[::]:50051')
    print("Servidor gRPC rodando na porta 50051...", flush=True)
    server.start()
    server.wait_for_termination()

if __name__ == '__main__':
    serve()