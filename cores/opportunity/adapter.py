from typing import Dict, Any

class SystemComponent:
    """Base class for system components with health checks."""

    def __init__(self, name: str):
        self.name = name
        self.health_status = "healthy"

    def health_check(self) -> Dict[str, Any]:
        return {"name": self.name, "status": self.health_status}
