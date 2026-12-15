import time


def run_periodically(worker, interval, once):
    if interval <= 0:
        raise ValueError("Interval must be a positive number of seconds.")
    while True:
        worker()
        if once:
            return
        time.sleep(interval)
