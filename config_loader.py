import os
import json
import logging
import nacos

logger = logging.getLogger(__name__)

class ConfigLoader:
    def __init__(self):
        self.server_addr = os.getenv("NACOS_SERVER_ADDR", "192.168.31.234:8848")
        self.namespace = os.getenv("NACOS_NAMESPACE", "public")
        self.data_id = os.getenv("NACOS_DATA_ID", "rss-pusher-config")
        self.group = os.getenv("NACOS_GROUP", "DEFAULT_GROUP")
        self.username = os.getenv("NACOS_USERNAME", "")
        self.password = os.getenv("NACOS_PASSWORD", "")
        self.config = {}

    def load_config(self):
        """Load configuration from Nacos."""
        try:
            logger.info(f"Connecting to Nacos server at {self.server_addr}...")
            client = nacos.NacosClient(
                self.server_addr, 
                namespace=self.namespace,
                username=self.username,
                password=self.password
            )
            
            logger.info(f"Fetching config for Data ID: {self.data_id}, Group: {self.group}")
            config_content = client.get_config(self.data_id, self.group)
            
            if not config_content:
                logger.error("Received empty config from Nacos.")
                return None
            
            self.config = json.loads(config_content)
            logger.info("Configuration loaded successfully.")
            return self.config
            
        except Exception as e:
            logger.error(f"Failed to load config from Nacos: {e}")
            # Fallback for testing if Nacos fails (optional, or just raise)
            # For this task, strict requirement is Nacos, so we might want to fail hard or return None
            return None

    def get_telegram_token(self):
        return self.config.get("telegram_token")

    def get_admin_ids(self):
        return self.config.get("admin_ids", [])
