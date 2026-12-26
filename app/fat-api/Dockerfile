# Module 9: "모델 파일이 들어간 대형 이미지" 시뮬레이션
#  - api 이미지 위에 압축되지 않는 랜덤 파일 레이어(SIZE_MB)를 얹는다
#  - 앱은 기동 시 이 파일을 읽지 않는다 -> SOCI lazy loading 효과가 극대화되는 형태
ARG BASE
FROM ${BASE}
ARG SIZE_MB=1024
USER root
RUN head -c "${SIZE_MB}M" /dev/urandom > /opt/model.bin
USER 10001
