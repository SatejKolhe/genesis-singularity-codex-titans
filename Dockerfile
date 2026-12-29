FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    g++ \
    make \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir pandas numpy

COPY . .

# Uncomment once your Linux C++17 TCP/JSON entrypoints are added:
# RUN mkdir -p exchange/build bot/build \
#     && g++ -std=c++17 -O2 -pthread exchange/main.cpp -o exchange/build/engine \
#     && g++ -std=c++17 -O2 -pthread bot/main.cpp -o bot/build/bot