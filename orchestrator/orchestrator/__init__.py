"""Cyber Range orchestrator.

Library + CLI chịu trách nhiệm biến một file topology (YAML) thành một sandbox
đang chạy: container cho mỗi node, Linux bridge cho mỗi network, veth pair cho
mỗi interface, cgroup limit cho mỗi container, và dọn sạch khi teardown.

Package này KHÔNG phụ thuộc vào backend (FastAPI/DB). Backend (Celery worker)
gọi vào `Orchestrator` thông qua API công khai trong `engine.py`.
"""

__version__ = "0.1.0"
