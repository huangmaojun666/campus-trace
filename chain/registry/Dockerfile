FROM python:3.13-slim
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=3 update \
    && apt-get -o Acquire::Retries=3 install -y --no-install-recommends openssl procps gawk libgomp1 uuid-runtime \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
COPY chain/registry/requirements.txt /tmp/registry.txt
RUN pip install --disable-pip-version-check --no-cache-dir -r requirements.txt -r /tmp/registry.txt
COPY runtime/air3/air.tgz runtime/air3/tassl.tgz runtime/air3/build_chain.sh runtime/air3/libbcos-c-sdk.so /opt/air/
RUN cd /opt/air && tar -xzf air.tgz fisco-bcos && tar -xzf tassl.tgz tassl-1.1.1b-linux-x86_64 && chmod +x fisco-bcos tassl-1.1.1b-linux-x86_64 && ./fisco-bcos --version
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FISCO_SDK_LIB=/opt/air/libbcos-c-sdk.so
COPY runtime/air3/get_account.sh /opt/air/
COPY backend/ backend/
COPY chain/ chain/
COPY contracts/Registry.sol contracts/
COPY build/contracts_Registry_sol_Registry.abi build/contracts_Registry_sol_Registry.bin build/
COPY tests/ tests/
COPY data/samples.json data/
COPY experiments/ experiments/
