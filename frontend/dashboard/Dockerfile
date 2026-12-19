FROM python:3.11-slim

WORKDIR /app

# Copy file cấu hình và mã nguồn cần thiết
COPY pyproject.toml README.md ./
COPY src ./src
COPY frontend ./frontend

# Cài đặt gói marstriage-ai kèm dependencies của dashboard
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir ".[dashboard]"

EXPOSE 8501

CMD ["streamlit", "run", "frontend/dashboard/app.py", "--server.port=8501", "--server.address=0.0.0.0"]