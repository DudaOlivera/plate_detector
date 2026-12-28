import streamlit as st
import grpc
import cv2
import numpy as np
import os
import sys
import tempfile
import time
import base64
import html
from datetime import datetime

st.set_page_config(
    layout="wide",
    page_title="Detector de Placas",
    page_icon="🔹",
    initial_sidebar_state="expanded"
)

# Pasta do app: permite rodar de qualquer diretório (ex.: streamlit run client/app.py)
APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

GRPC_ADDRESS = os.getenv("GRPC_ADDRESS", "localhost:50051")

def load_css(file_name):
    try:
        with open(os.path.join(APP_DIR, file_name)) as f:
            st.markdown(f'<style>{f.read()}</style>', unsafe_allow_html=True)
    except FileNotFoundError:
        st.error(f"Arquivo {file_name} não encontrado!")

load_css("style.css")

try:
    import client_pb2
    import client_pb2_grpc
except ImportError:
    st.error("client_pb2.py ou client_pb2_grpc.py não encontrados. Verifique a compilação dos protos.")
    st.stop()

@st.cache_data(ttl=5, show_spinner=False)
def grpc_server_is_up():
    try:
        with grpc.insecure_channel(GRPC_ADDRESS) as channel:
            grpc.channel_ready_future(channel).result(timeout=1)
        return True
    except grpc.FutureTimeoutError:
        return False

MAX_FRAME_WIDTH = 1280
JPEG_QUALITY = 95
MAX_TABLE_ROWS = 15
THUMB_HEIGHT = 32
def stream_video(video_path, speed=1.0):
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    frame_interval = 1.0 / (fps * speed)
    next_time = time.time()
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
        if frame is None or frame.size == 0:
            continue
        # Mantém a proporção original; só reduz vídeos muito grandes
        height, width = frame.shape[:2]
        if width > MAX_FRAME_WIDTH:
            scale = MAX_FRAME_WIDTH / width
            frame = cv2.resize(frame, (MAX_FRAME_WIDTH, int(height * scale)), interpolation=cv2.INTER_AREA)
        ok, buffer = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY])
        if not ok:
            continue
        # Espera só o que falta para manter a velocidade escolhida
        next_time += frame_interval
        delay = next_time - time.time()
        if delay > 0:
            time.sleep(delay)
        else:
            next_time = time.time()
        yield client_pb2.Frame(image=buffer.tobytes())
    cap.release()

def make_thumbnail(plate_bytes):
    """Miniatura da placa em base64 para mostrar na tabela."""
    if not plate_bytes:
        return ""
    img = cv2.imdecode(np.frombuffer(plate_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        return ""
    h, w = img.shape[:2]
    img = cv2.resize(img, (max(1, int(w * THUMB_HEIGHT / h)), THUMB_HEIGHT), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode('.jpg', img, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    return base64.b64encode(buf.tobytes()).decode() if ok else ""

def render_table(detections):
    if not detections:
        return '<div class="plates-empty">Nenhuma placa detectada ainda</div>'
    rows = []
    for plate, info in list(detections.items())[:MAX_TABLE_ROWS]:
        thumb = f'<img src="data:image/jpeg;base64,{info["thumb"]}">' if info["thumb"] else ""
        type_class = "tag-mercosul" if info["type"] == "Mercosul" else "tag-trad"
        rows.append(
            f'<tr><td class="thumb">{thumb}</td>'
            f'<td class="plate">{html.escape(plate)}</td>'
            f'<td><span class="tag {type_class}">{html.escape(info["type"])}</span></td>'
            f'<td class="muted">{info["time"]}</td>'
            f'<td class="muted">{info["count"]}x</td></tr>'
        )
    return (
        f'<div class="plates-header">Placas detectadas <span>{len(detections)}</span></div>'
        '<table class="plates-table"><thead><tr><th></th><th>Placa</th><th>Tipo</th>'
        '<th>Hora</th><th>Vezes</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table>'
    )

def main():

    with st.sidebar:
        st.markdown("### 📘 Arquivo de Vídeo")
        uploaded_file = st.file_uploader("Upload", type=["mp4", "avi", "mkv"], label_visibility="collapsed")
        start_processing = False
        speed = 0.75
        if uploaded_file:
            st.write("")
            speed = st.select_slider(
                "Velocidade do vídeo",
                options=[0.25, 0.5, 0.75, 1.0],
                value=0.75,
                format_func=lambda v: f"{v:g}x",
            )
            start_processing = st.button("INICIAR SISTEMA")

        st.markdown("---")

        sidebar_status = st.empty()
        sidebar_status.markdown("""
        <div class="plate-container">
        <div class="plate-header">Aguardando</div>
        <div class="plate-text" style="color:#444;">---</div>
        </div>
        """, unsafe_allow_html=True)

    st.write("")

    st.markdown('<div class="main-title">Sistema de detecção e reconhecimento de placas veiculares</div>', unsafe_allow_html=True)
    col_video, col_table = st.columns([3, 2], gap="medium")
    with col_video:
        video_placeholder = st.empty()
    with col_table:
        table_placeholder = st.empty()
        table_placeholder.markdown(render_table({}), unsafe_allow_html=True)
    if not start_processing:
        video_placeholder.markdown("""
        <div style="background-color:#1e1e1e; border-radius:10px; height:500px; display:flex;
        align-items:center; justify-content:center; border: 1px dashed #333;">
        <span style="color:#444; font-size:1.2rem; font-family:'Roboto';">Aguardando sinal de vídeo...</span>
        </div>
        """, unsafe_allow_html=True)

    if uploaded_file and start_processing:
        suffix = os.path.splitext(uploaded_file.name)[1] or ".mp4"
        tfile = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tfile.write(uploaded_file.getbuffer())
        video_path = tfile.name
        tfile.close()

        detections = {}  # placa -> dados da linha; mais recente primeiro
        frames_shown = 0
        try:
            probe = cv2.VideoCapture(video_path)
            video_ok = probe.isOpened() and probe.read()[0]
            probe.release()
            if not video_ok:
                st.error("Não foi possível abrir o vídeo. Tente outro arquivo ou formato (MP4 H.264 funciona melhor).")
                return
            if not grpc_server_is_up():
                st.error(f"Servidor de detecção offline em {GRPC_ADDRESS}. Rode: python server/server.py")
                return
            channel_opts = [('grpc.max_receive_message_length', 10 * 1024 * 1024)]
            with grpc.insecure_channel(GRPC_ADDRESS, options=channel_opts) as channel:
                stub = client_pb2_grpc.PlateDatectorStub(channel)
                responses = stub.StreamFrames(stream_video(video_path, speed))

                for response in responses:
                    if not response.full_image: continue

                    img_np = np.frombuffer(response.full_image, np.uint8)
                    frame = cv2.imdecode(img_np, cv2.IMREAD_COLOR)
                    if frame is None:
                        continue

                    if response.characters:
                        sidebar_status.markdown(f"""
                        <div class="plate-container">
                        <div class="plate-header">Placa Identificada</div>
                        <div class="plate-text">{response.characters}</div>
                        </div>
                        """, unsafe_allow_html=True)

                        plate = response.characters
                        previous = detections.pop(plate, None)
                        detections = {plate: {
                            "type": response.plate_type,
                            "time": datetime.now().strftime('%H:%M:%S'),
                            "count": (previous["count"] + 1) if previous else 1,
                            "thumb": make_thumbnail(response.plate_image) or (previous["thumb"] if previous else ""),
                        }, **detections}
                        table_placeholder.markdown(render_table(detections), unsafe_allow_html=True)

                        cv2.rectangle(frame, (0, 0), (200, 50), (20, 20, 20), -1)
                        cv2.rectangle(frame, (0, 0), (200, 50), (51, 153, 255), 2)
                        cv2.putText(frame, response.characters, (15, 38),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (51, 153, 255), 2, cv2.LINE_AA)
                    frames_shown += 1
                    video_placeholder.image(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), channels="RGB", use_container_width=True)

            st.success(f"Vídeo finalizado: {frames_shown} frames processados, {len(detections)} placa(s) diferente(s).")
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.UNAVAILABLE:
                st.error(f"A conexão com o servidor caiu ({GRPC_ADDRESS}). Verifique se python server/server.py está rodando.")
            else:
                st.error(f"Erro no servidor de detecção: {e.details()}")
        except Exception as e:
            st.error(f"Erro geral: {e}")
        finally:
            if os.path.exists(video_path):
                os.unlink(video_path)

if __name__ == '__main__':
    main()