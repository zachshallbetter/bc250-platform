# BC-250 synthetic cloud workbench. Python-only: no Cargo, compiler, device drivers
# or physical hardware adapters are installed in the runtime image.
FROM python:3.12-slim-bookworm
WORKDIR /app
COPY apps/bc250-cloud/python/ /app/
# Only reviewed workbench exports (tools/bios_profile.py --export-workbench) live in profiles/.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 BC250_FIRMWARE_PROFILE_DIR=/app/profiles
RUN python -m unittest discover -s /app -p 'test_*.py' -v
RUN adduser --system --uid 10001 --home /home/bc250 --group bc250
USER bc250
EXPOSE 8080
CMD ["python", "-u", "/app/server.py"]
