# The agent's own image plus the test tools. Build the agent image first.
FROM crm-voice-guide-agent
USER root
RUN pip install --no-cache-dir pytest==9.1.0 pytest-asyncio==1.5.0
USER appuser
WORKDIR /tests
CMD ["pytest", "-q"]
