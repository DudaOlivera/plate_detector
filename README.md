# Sistema de Reconhecimento de Placas Veiculares (LPR)

## Visão Geral

Sistema de License Plate Recognition (LPR) desenvolvido em Python, utilizando técnicas de visão computacional e inteligência artificial para detectar e reconhecer placas veiculares em vídeos.

O projeto utiliza uma arquitetura cliente-servidor, com comunicação via gRPC, processamento de imagens com OpenCV, detecção de objetos com YOLOv8 e reconhecimento de caracteres com EasyOCR.

## Interface da Aplicação

Processamento de vídeo e visualização da placa identificada.

![Interface do sistema](docs/images/interface-deteccao.png)

Tabela de placas detectadas, apresentando imagem, placa, tipo, horário e quantidade de leituras.

![Tabela de placas detectadas](docs/images/interface-tabela-placas.png)

## Funcionalidades

- Detecção de placas veiculares em vídeos.
- Reconhecimento de caracteres utilizando OCR.
- Identificação de placas tradicionais e Mercosul.
- Validação e correção de caracteres semelhantes.
- Processamento de vídeo com velocidade ajustável.
- Comunicação cliente-servidor via gRPC.
- Armazenamento de registros no MongoDB.
- Visualização das placas detectadas durante o processamento.
- Suporte à execução em CPU e GPU CUDA.

## Modelo e Dataset

O modelo de detecção de placas (`server/best.pt`) foi desenvolvido pelas autoras do projeto, Maria Eduarda e Maria Júlia.

- **Dataset próprio:** imagens de placas veiculares anotadas manualmente utilizando a ferramenta YOLO Mark.
- **Treinamento:** modelo treinado com YOLOv8 (Ultralytics) a partir do dataset desenvolvido.
- **Reconhecimento:** utilização do EasyOCR para extração dos caracteres das placas detectadas.

## Tecnologias Utilizadas

| Tecnologia | Finalidade |
| --- | --- |
| Python | Linguagem principal |
| YOLOv8 | Detecção de placas veiculares |
| OpenCV | Processamento de imagens e vídeos |
| EasyOCR | Reconhecimento de caracteres |
| gRPC | Comunicação cliente-servidor |
| Protocol Buffers | Serialização de mensagens |
| MongoDB | Persistência de dados |
| Streamlit | Interface web |
| NumPy | Manipulação de imagens |
| PyTorch | Suporte ao processamento de modelos de IA |
| Regex | Validação dos formatos das placas |

## Arquitetura

O sistema é dividido em dois componentes principais:

- **Cliente:** responsável pelo recebimento do vídeo, envio dos frames e apresentação dos resultados.
- **Servidor:** responsável pela detecção, reconhecimento, validação e persistência dos registros.

```mermaid
flowchart TD
    A[Upload de vídeo] --> B[Extração de frames - OpenCV]
    B -->|gRPC| C[Servidor]
    C --> D[Detecção - YOLOv8]
    D --> E[Recorte da placa]
    E --> F[Reconhecimento - EasyOCR]
    F --> G[Validação dos caracteres]
    G --> H[MongoDB]
    G -->|gRPC| I[Interface Streamlit]
```

## Estrutura do Projeto

```text
plate_detector/
├── client/
│   ├── .streamlit/
│   │   └── config.toml
│   ├── app.py
│   ├── client.py
│   ├── client.proto
│   ├── client_pb2.py
│   ├── client_pb2_grpc.py
│   └── style.css
├── server/
│   ├── best.pt
│   ├── server.py
│   ├── server.proto
│   ├── server_pb2.py
│   └── server_pb2_grpc.py
├── docs/
│   └── images/
├── requirements.txt
├── .gitignore
└── README.md
```

### Cliente

- `app.py`: interface web desenvolvida com Streamlit.
- `client.py`: cliente de linha de comando para processamento de vídeos e exportação dos resultados em JSON.
- `client.proto`: definição do contrato de comunicação gRPC.
- `client_pb2.py` e `client_pb2_grpc.py`: arquivos gerados pelo Protocol Buffers e gRPC.
- `style.css`: estilização da interface.
- `.streamlit/config.toml`: configurações da aplicação Streamlit.

### Servidor

- `server.py`: processamento dos frames, detecção, OCR, validação e armazenamento dos registros.
- `best.pt`: modelo YOLOv8 treinado para detecção de placas.
- `server.proto`: definição do contrato de comunicação gRPC.
- `server_pb2.py` e `server_pb2_grpc.py`: arquivos gerados pelo Protocol Buffers e gRPC.

## Funcionamento do Servidor

1. Recebe os frames enviados pelo cliente via gRPC.
2. Valida e processa as imagens utilizando OpenCV.
3. Detecta a localização da placa com YOLOv8.
4. Extrai a região de interesse (ROI).
5. Reconhece os caracteres utilizando EasyOCR.
6. Valida o formato da placa e realiza correções quando necessário.
7. Armazena os resultados e as imagens.
8. Retorna os dados processados ao cliente.

### Validação das Placas

O sistema reconhece dois formatos brasileiros:

| Tipo | Formato | Exemplo |
| --- | --- | --- |
| Tradicional | LLLNNNN | ABC1234 |
| Mercosul | LLLNLNN | ABC1D23 |

A validação utiliza expressões regulares (Regex) e correção de caracteres visualmente semelhantes, considerando suas posições e a confiança do OCR.

As correções são realizadas quando a confiança é de pelo menos 0,8. Resultados inválidos ou ambíguos são descartados, priorizando a leitura válida de maior confiança.

### Persistência dos Dados

Os registros são armazenados no MongoDB, contendo:

- Placa reconhecida.
- Tipo da placa.
- Data e horário.
- Confiança do OCR.
- Caminho da imagem da placa.
- Caminho do frame completo.

O sistema utiliza um intervalo mínimo de cinco segundos entre registros da mesma placa, reduzindo a duplicidade de dados.

Caso o MongoDB esteja indisponível, o processamento das placas continua, sem a persistência no banco de dados.

## Funcionamento do Cliente

A interface Streamlit permite:

- Upload de vídeos nos formatos MP4, AVI e MKV, com limite de 500 MB.
- Ajuste da velocidade de reprodução entre 0,25x e 1x.
- Visualização do vídeo durante o processamento.
- Exibição da última placa reconhecida.
- Consulta das 15 placas detectadas mais recentemente.
- Visualização da quantidade de leituras de cada placa.

O cliente também possui uma alternativa de execução via linha de comando, com exportação dos resultados para `plates_data.json`.

## Instalação e Execução

### Pré-requisitos

- Python 3
- MongoDB
- Git

### 1. Clonar o repositório

```bash
git clone https://github.com/DudaOlivera/plate_detector.git
cd plate_detector
```

### 2. Criar um ambiente virtual

```bash
python -m venv .venv
```

Linux/macOS:

```bash
source .venv/bin/activate
```

Windows:

```bash
.venv\Scripts\activate
```

### 3. Instalar as dependências

```bash
pip install -r requirements.txt
```

Na primeira execução, o EasyOCR realiza o download dos modelos necessários para o reconhecimento de caracteres.

### 4. Iniciar o MongoDB

Certifique-se de que o MongoDB esteja instalado e em execução.

Caso necessário, inicie manualmente:

```bash
mongod
```

### 5. Iniciar o servidor gRPC

Na pasta raiz do projeto:

```bash
python server/server.py
```

O servidor estará disponível na porta `50051`.

### 6. Iniciar a interface

Em outro terminal, com o ambiente virtual ativado:

```bash
cd client
streamlit run app.py
```

### Execução via linha de comando

Como alternativa à interface web:

```bash
cd client
python client.py caminho/do/video.mp4
```

## Autoras

Projeto desenvolvido de forma colaborativa por:

- Maria Eduarda de Souza de Oliveira
- Maria Júlia Siqueira Félix