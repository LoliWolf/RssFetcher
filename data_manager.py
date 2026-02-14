import json
import os
import logging
import time
from threading import Lock

logger = logging.getLogger(__name__)

SUBSCRIPTIONS_FILE = "subscriptions.json"
STATE_FILE = "processed_entries.json"

class DataManager:
    def __init__(self):
        self.subscriptions_file = SUBSCRIPTIONS_FILE
        self.state_file = STATE_FILE
        self.subscriptions = self._load_json(self.subscriptions_file)
        self.state = self._load_json(self.state_file)
        self.lock = Lock()
        self.migrate_data()

    def migrate_data(self):
        """Migrate old data format to new format."""
        changed = False
        current_time = time.time()
        for chat_id, config in self.subscriptions.items():
            # Migrate interval to each feed
            default_interval = config.get("interval", "5m")
            if "interval" in config:
                del config["interval"]
                changed = True
            
            for feed in config.get("feeds", []):
                if "interval" not in feed:
                    feed["interval"] = default_interval
                    changed = True
                if "last_push_date" not in feed or feed["last_push_date"] == 0:
                    # If 0, initialize to current time to prevent flooding history
                    feed["last_push_date"] = current_time
                    changed = True
        
        if changed:
            logger.info("Migrated subscriptions data to new format.")
            self._save_json(self.subscriptions_file, self.subscriptions)

    def _load_json(self, filepath):
        if os.path.exists(filepath):
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Failed to load {filepath}: {e}")
        return {}

    def _save_json(self, filepath, data):
        try:
            # Using a lock to prevent race conditions if multiple threads access this (though we mainly use async)
            with self.lock:
                with open(filepath, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Failed to save {filepath}: {e}")

    def get_subscriptions(self):
        return self.subscriptions

    def get_chat_config(self, chat_id):
        chat_id = str(chat_id)
        if chat_id not in self.subscriptions:
            self.subscriptions[chat_id] = {"feeds": []}
            self._save_json(self.subscriptions_file, self.subscriptions)
        return self.subscriptions[chat_id]

    def add_feed(self, chat_id, url, name, interval="5m"):
        chat_id = str(chat_id)
        config = self.get_chat_config(chat_id)
        # Check if feed already exists
        for feed in config["feeds"]:
            if feed["url"] == url:
                return False, "Feed already exists"
        
        config["feeds"].append({
            "url": url, 
            "name": name, 
            "interval": interval,
            "last_push_date": time.time() # Initialize to current time
        })
        self._save_json(self.subscriptions_file, self.subscriptions)
        return True, "Feed added successfully"

    def remove_feed(self, chat_id, url):
        chat_id = str(chat_id)
        if chat_id not in self.subscriptions:
            return False, "Chat not configured"
        
        feeds = self.subscriptions[chat_id]["feeds"]
        initial_len = len(feeds)
        self.subscriptions[chat_id]["feeds"] = [f for f in feeds if f["url"] != url]
        
        if len(self.subscriptions[chat_id]["feeds"]) < initial_len:
            self._save_json(self.subscriptions_file, self.subscriptions)
            return True, "Feed removed"
        return False, "Feed not found"

    def set_feed_interval(self, chat_id, url, interval):
        chat_id = str(chat_id)
        valid_intervals = ["10s", "30s", "1m", "2m", "5m", "10m"]
        if interval not in valid_intervals:
            return False, f"Invalid interval. Choose from: {', '.join(valid_intervals)}"
        
        config = self.get_chat_config(chat_id)
        for feed in config["feeds"]:
            if feed["url"] == url:
                feed["interval"] = interval
                self._save_json(self.subscriptions_file, self.subscriptions)
                return True, f"Interval set to {interval} for {feed['name']}"
        
        return False, "Feed not found"

    def update_last_push_date(self, chat_id, url, timestamp):
        chat_id = str(chat_id)
        config = self.get_chat_config(chat_id)
        for feed in config["feeds"]:
            if feed["url"] == url:
                feed["last_push_date"] = timestamp
                self._save_json(self.subscriptions_file, self.subscriptions)
                return

    def get_processed_ids(self, url):
        return set(self.state.get(url, []))

    def add_processed_ids(self, url, new_ids):
        if not new_ids:
            return
        
        current_ids = set(self.state.get(url, []))
        current_ids.update(new_ids)
        # Keep only the last 200 IDs to prevent unlimited growth
        self.state[url] = list(current_ids)[-200:]
        self._save_json(self.state_file, self.state)

    def is_new_entry(self, url, entry_id):
        return entry_id not in self.state.get(url, [])
