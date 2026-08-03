"""
common/throttle.py - Gioi han bang thong (R2.6). Dung chung cho ben gui:
client dung khi UPLOAD, server dung khi gui chunk DOWNLOAD.

Cach hoat dong: sau moi lan truyen n byte, goi consume(n). Neu tinh ra dang
gui NHANH hon nguong cho phep thi sleep bu phan chenh -> toc do trung binh
khong vuot rate.
"""
import time


class Throttle:
    def __init__(self, rate_bps):
        # rate_bps: byte/giay. None hoac <=0 => khong gioi han.
        self.rate = rate_bps
        self.sent = 0
        self.t0 = time.monotonic()

    def consume(self, n):
        if not self.rate or self.rate <= 0:
            return
        self.sent += n
        target = self.sent / self.rate                  # thoi gian "dang le" phai mat
        delay = target - (time.monotonic() - self.t0)   # so voi thoi gian thuc da troi
        if delay > 0:
            time.sleep(delay)
