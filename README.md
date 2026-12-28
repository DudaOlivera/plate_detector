# 📘 Documentação do Sistema de Detecção de Placas (LPR)

## 1. Visão Geral do Projeto
Este projeto é um sistema de **LPR (License Plate Recognition)** que utiliza Inteligência Artificial para identificar e ler placas de veículos em vídeos.

A arquitetura funciona no modelo **Cliente-Servidor** usando **gRPC** para comunicação:

* **Cliente (`app.py`):** A interface visual onde o usuário envia o vídeo.
* **Servidor (`server.py`):** Onde ocorre o processamento pesado (IA, leitura de texto e banco de dados).

### Interface

Vídeo em processamento, com a placa identificada no canto e a tabela de placas detectadas ao lado:

![Interface do sistema detectando uma placa](docs/images/interface-deteccao.png)

Tabela com várias placas detectadas, mostrando miniatura, tipo (Mercosul ou Tradicional), horário e quantidade de leituras:

![Tabela de placas detectadas](docs/images/interface-tabela-placas.png)

---

## 2. Estrutura de Arquivos

Baseado na estrutura da pasta, aqui está a função de cada arquivo importante:

### 📂 Pasta `client/`
* **`app.py`**: É o frontend feito em **Streamlit**. Ele pega o vídeo, manda para o servidor e mostra o resultado na tela.
* **`client_pb2.py`** e **`client_pb2_grpc.py`**: Arquivos gerados automaticamente pelo gRPC. Eles servem para o `app.py` saber como "conversar" com o servidor.
* **`client.py`**: Cliente de linha de comando. Envia um vídeo (arquivo ou URL) ao servidor e grava os resultados em `plates_data.json`.
* **`client.proto`**: Contrato gRPC do cliente (igual ao `server.proto`).
* **`style.css`**: Arquivo de estilo para deixar a interface do Streamlit mais bonita.
* **`.streamlit/config.toml`**: Configuração do Streamlit (limite de upload de 500 MB).

### 📂 Pasta `server/`
* **`server.py`**: O "cérebro" do sistema. Roda a IA (YOLO), faz o OCR (EasyOCR) e salva no banco de dados.
* **`best.pt`**: O modelo treinado da IA (YOLOv8). É esse arquivo que "sabe" o que é uma placa.
* **`server.proto`**: O contrato. Define as regras de comunicação entre cliente e servidor (quais dados entram e quais saem).
* **`server_pb2...`**: Arquivos de apoio gerados pelo gRPC para o servidor funcionar.

---

## 3. Como funciona o Servidor (`server/server.py`)

Este script fica rodando esperando receber imagens. O fluxo dele é:

1.  **Recebe a imagem** via gRPC. Frames corrompidos são ignorados.
2.  **Detecta a placa**: Usa o **YOLO** (`best.pt`) para encontrar onde está a placa na imagem.
3.  **Recorta a placa**: Pega apenas o pedaço da imagem que interessa (ROI).
4.  **Lê o texto (OCR)**: Usa o **EasyOCR** para transformar a imagem da placa em texto. Usa a GPU (CUDA) se houver; senão, a CPU.
5.  **Valida a placa** (`validate_plate`):
    * Se o texto já está no formato **Tradicional** (`ABC1234`) ou **Mercosul** (`ABC1D23`), é aceito como está.
    * Senão, corrige caracteres parecidos (ex: 'B' ↔ '8', 'O' ↔ '0') só nas posições em que o formato exige letra ou número, e só quando a confiança do OCR é de pelo menos 0,8.
    * Textos inválidos ou ambíguos são descartados. Entre várias leituras válidas, fica a de maior confiança.
6.  **Salva os dados** (no máximo uma vez a cada 5 segundos por placa):
    * Grava a imagem da placa em `plates/` e o frame completo em `full_images/`.
    * Grava os dados (placa, tipo, data/hora, confiança e caminhos das imagens) no **MongoDB**.
    * Se o MongoDB estiver fora do ar, o servidor continua detectando e só deixa de gravar no banco.
7.  **Devolve a resposta**: Manda a placa lida e as imagens de volta para o `app.py`.

---

## 4. Como funciona o Cliente (`client/app.py`)

Este script roda no navegador. O fluxo é:

1.  **Interface**: Página web onde você faz upload de um vídeo (`.mp4`, `.avi`, `.mkv`, até 500 MB) e escolhe a velocidade de reprodução (0.25x a 1x).
2.  **Streaming**: Quebra o vídeo em frames e envia um por um para o servidor, no ritmo do fps original do vídeo multiplicado pela velocidade escolhida.
3.  **Visualização**:
    * Mostra o vídeo com a última placa lida no canto superior esquerdo.
    * Mostra a última placa na barra lateral.
    * Monta a tabela **Placas detectadas** com miniatura, placa, tipo, horário e quantas vezes ela foi lida (as 15 mais recentes).
4.  **Banco de Dados**: O cliente não grava no MongoDB. Essa responsabilidade é só do servidor.

---

## 5. Tecnologias Utilizadas

Ferramentas principais do projeto:

* **Linguagem:** Python 3.x
* **Comunicação:** gRPC (Protocol Buffers)
* **Visão Computacional:** OpenCV e Ultralytics YOLOv8
* **OCR (Leitura de Texto):** EasyOCR
* **Interface Web:** Streamlit
* **Banco de Dados:** MongoDB

---

## 6. Como Rodar o Projeto (Passo a Passo)
### Passo 0: Instalar as dependências
Na pasta raiz do projeto:
```bash
pip install -r requirements.txt
```
Na primeira execução do servidor, o EasyOCR baixa os modelos de leitura (cerca de 100 MB). Se houver GPU com CUDA, ela é usada; senão, o OCR roda na CPU.


Para o sistema funcionar, você precisa abrir **3 terminais** diferentes.

### Passo 1: Iniciar o Banco de Dados
Certifique-se de que o MongoDB está instalado e rodando.
*(Geralmente ele já roda como serviço no Linux/Windows, mas se precisar iniciar manualmente)*:
```bash
mongod
```

### Passo 2: Iniciar o Servidor (O Cérebro)

Abra o terminal na pasta raiz do projeto e rode:

**Linux / Mac:**

```bash
python server/server.py
```

**Windows:**

```bash
python server\server.py
```

*Você verá a mensagem: "Servidor gRPC rodando na porta 50051..."*

### Passo 3: Iniciar o Cliente (A Interface)

Abra outro terminal, entre na pasta `client/` e rode a interface:

```bash
cd client
streamlit run app.py
```

Ou use o cliente de linha de comando:

```bash
cd client
python client.py caminho/do/video.mp4
```
