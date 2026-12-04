from khanh_tool.services.base_service import BaseService
from khanh_tool.services.network_service import NetworkService, AdapterInfo
from khanh_tool.services.system_service import SystemService, ServiceStatus
from khanh_tool.services.user_service import UserService

# Singleton instances dung chung toan app
network_svc = NetworkService()
system_svc  = SystemService()
user_svc    = UserService()

__all__ = [
    "BaseService",
    "NetworkService", "AdapterInfo", "network_svc",
    "SystemService",  "ServiceStatus", "system_svc",
    "UserService",    "user_svc",
]
