# Keep the existing HTTP service and add the official CPU research backend.
FROM ghcr.io/guillaumemeyer/watermarks-remover:markllm-latest AS statistical

FROM ghcr.io/guillaumemeyer/watermarks-remover:latest
USER root
COPY --from=statistical /usr/local/lib/python3.14/site-packages/ /usr/local/lib/python3.14/site-packages/
COPY --from=statistical /opt/markllm/ /opt/markllm/
COPY clean_strategy.json /app/config/clean_strategy.json
RUN mkdir -p /home/remover/.cache/huggingface && chown -R remover /home/remover/.cache
ENV MARKLLM_DIR=/opt/markllm \
    MARKLLM_MODEL=facebook/opt-125m \
    WATERMARKS_MARKLLM_SCHEME=kgw \
    WATERMARKS_MARKLLM_TIMEOUT=180 \
    HF_HOME=/home/remover/.cache/huggingface \
    MPLCONFIGDIR=/tmp/matplotlib \
    OMP_NUM_THREADS=2 \
    MKL_NUM_THREADS=2
USER remover
