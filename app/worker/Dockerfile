FROM public.ecr.aws/docker/library/python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY worker.py .

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
# Lab 7 하드닝: readonlyRootFilesystem 에서 /tmp 만 태스크 볼륨으로 쓰기 허용.
# Fargate bind mount 볼륨은 기본이 root:root 0755 라 USER 10001 이 쓸 수 없다.
# VOLUME 으로 선언하면 이미지 경로의 소유자/권한(여기서는 1777)이 볼륨에 적용된다.
RUN chmod 1777 /tmp
VOLUME ["/tmp"]

USER 10001

CMD ["python", "worker.py"]
