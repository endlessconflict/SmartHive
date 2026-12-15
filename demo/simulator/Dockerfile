# One image for the five simulated nodes (sim.py, one per container) and the control panel (panel.py).
# Build context: the repository root (see docker-compose.yml). iproute2 gives the node `tc` to shape its link.
FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends iproute2 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir paho-mqtt==2.1.0 onnxruntime==1.20.1 numpy==2.2.1 opencv-python-headless==4.10.0.84
WORKDIR /app
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
COPY edge/raspberry/pi_node ./pi_node
COPY demo/simulator/model ./model
COPY demo/simulator/corpus /corpus
COPY demo/simulator/detector.py demo/simulator/edge.py demo/simulator/control.py demo/simulator/sim.py demo/simulator/panel.py ./
COPY demo/simulator/demo-ctl /usr/local/bin/demo-ctl
RUN sed -i 's/\r$//' /usr/local/bin/demo-ctl && chmod +x /usr/local/bin/demo-ctl
EXPOSE 8090 8091
CMD ["python", "sim.py"]
