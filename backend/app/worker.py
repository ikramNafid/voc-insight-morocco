import logging
import time

from app.services.google_maps_sync import process_one_google_maps_job, run_due_syncs

logging.basicConfig(level=logging.INFO)

if __name__ == "__main__":
    while True:
        try:
            run_due_syncs()
        except Exception:
            logging.exception("Google Maps schedule scan failed; the worker will continue checking persisted jobs")
        try:
            did_work = process_one_google_maps_job()
        except Exception:
            logging.exception("Google Maps job processing failed; durable jobs will be retried")
            did_work = False
        if did_work:
            continue
        time.sleep(30)
