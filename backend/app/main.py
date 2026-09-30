from fastapi import FastAPI
from .models.echo_request import EchoRequest

app = FastAPI()


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/echo")
def echo(request: EchoRequest):
    return {"message": request.message}
