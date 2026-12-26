FROM public.ecr.aws/docker/library/python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# curl: ECS Exec 디버깅용 (Lab 7: 프로덕션 이미지에서 디버깅 도구를 둘 것인가?)
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER 10001
EXPOSE 8080

# exec form: uvicorn이 PID 1(또는 init 하위)로 SIGTERM을 직접 받는다.
# shell form(CMD uvicorn ...)이면 /bin/sh 가 시그널을 전달하지 않아 stopTimeout 후 SIGKILL 된다.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--timeout-graceful-shutdown", "20"]
