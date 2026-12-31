FROM python:3.12-slim
WORKDIR /app
COPY doctor.py tracking.py receiver.py hub.py ./
RUN mkdir /app/data && chown 10001:10001 /app/data
COPY web/ web/
ENV DOCTOR_BIND=0.0.0.0
USER 10001:10001
CMD ["python", "-B", "doctor.py"]
