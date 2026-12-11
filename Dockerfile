FROM nokodo/twitchdropsminer@sha256:8aeabc094e55be225fe2be1551083423505844b07060bfba9abce380ff52cdb4
RUN add-pkg python3 py3-pip python3-tkinter && \
    python3 -m venv /opt/miner-env
COPY requirements.lock /tmp/miner-requirements.txt
RUN /opt/miner-env/bin/pip install --no-cache-dir -r /tmp/miner-requirements.txt
COPY vendor/twitchdropsminer/ /TwitchDropsMiner/
COPY app/ /TwitchDropsMiner/
COPY startapp.sh /startapp.sh
RUN chmod 755 /startapp.sh
EXPOSE 5801
