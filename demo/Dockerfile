FROM python:3.12-slim
WORKDIR /board
COPY demo/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY LICENSE pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY demo/board.py demo/board.html demo/profile.toml ./
RUN cp profile.toml doctor.toml
CMD ["uvicorn", "board:application", "--host", "127.0.0.1", "--port", "8001", "--no-access-log"]
