# L'immagine di valutazione aggiunge PyTorch per CPU e i componenti OCR richiesti da
# Docling.

# Evaluation only: never used by application Compose services.
ARG BACKEND_IMAGE=agentic-rag-backend:latest
FROM ${BACKEND_IMAGE}

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && python -m ensurepip \
    && python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu 'torch==2.15.0+cpu' 'torchvision==0.29.2+cpu' \
    && python -m pip install --no-cache-dir 'docling-slim[convert-core,format-pdf,models-local,feat-ocr-rapidocr-onnx]==2.150.0' 'docling-core==2.107.0' 'docling-parse==7.26.0' 'rapidocr==3.10.0' 'onnxruntime==1.30.0'
USER appuser
ENTRYPOINT ["python", "-B"]
CMD ["-c", "import docling; print('Docling evaluation dependencies available')"]
