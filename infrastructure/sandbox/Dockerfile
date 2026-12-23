FROM python:3.12-alpine

# Minimal unprivileged sandbox runtime for Orbit ASI05 execution.
# No secrets, no package managers needed at runtime, runs as nobody (65534:65534).
RUN mkdir -p /sandbox && chmod 0555 /sandbox

WORKDIR /tmp
USER 65534:65534

CMD ["python3", "--version"]
