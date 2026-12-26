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
# Lab 7 하드닝: readonlyRootFilesystem 에서 /tmp 만 태스크 볼륨으로 쓰기 허용.
# Fargate bind mount 볼륨은 기본이 root:root 0755 라 USER 10001 이 쓸 수 없다.
# VOLUME 으로 선언하면 이미지 경로의 소유자/권한(여기서는 1777)이 볼륨에 적용된다.
RUN chmod 1777 /tmp
VOLUME ["/tmp"]

USER 10001
EXPOSE 8080

# exec form: uvicorn이 PID 1(또는 init 하위)로 SIGTERM을 직접 받는다.
# shell form(CMD uvicorn ...)이면 /bin/sh 가 시그널을 전달하지 않아 stopTimeout 후 SIGKILL 된다.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--timeout-graceful-shutdown", "20"]
