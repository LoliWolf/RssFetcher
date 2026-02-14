import feedparser
from curl_cffi import requests
import logging
import os
from datetime import datetime

logger = logging.getLogger(__name__)

# Force proxy settings (from user config)
os.environ["HTTP_PROXY"] = "http://127.0.0.1:10809"
os.environ["HTTPS_PROXY"] = "http://127.0.0.1:10809"
os.environ["NO_PROXY"] = "localhost,127.0.0.1"

import time
import calendar

class RSSFetcher:
    def __init__(self):
        self.proxies = {
            'http': 'http://127.0.0.1:10809',
            'https': 'http://127.0.0.1:10809'
        }
        # Headers are less critical with impersonate, but good to have some
        self.headers = {
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Cache-Control': 'max-age=0'
        }
    
    def fetch(self, url):
        """
        Fetch and parse RSS feed using curl_cffi to bypass TLS fingerprinting.
        Returns a list of entries (dictionaries) or None if failed.
        """
        try:
            logger.info(f"Fetching RSS from: {url}")
            
            # Use curl_cffi requests with impersonation
            response = requests.get(
                url, 
                impersonate="chrome120",
                proxies=self.proxies,
                headers=self.headers,
                timeout=30
            )
            
            if response.status_code != 200:
                logger.warning(f"Failed to fetch {url}, status code: {response.status_code}")
                if response.status_code == 403:
                    logger.debug(f"403 Response Headers: {response.headers}")
                    logger.debug(f"403 Response Body (first 500 chars): {response.text[:500]}")
                return None
            
            # Parse the content
            feed = feedparser.parse(response.text)
            
            if hasattr(feed, 'bozo_exception') and feed.bozo_exception:
                logger.warning(f"Feed parsing warning for {url}: {feed.bozo_exception}")
                # We continue even if there's a bozo exception, as feedparser often returns usable data
            
            if not feed.entries:
                logger.info(f"No entries found in feed: {url}")
                return []
                
            return feed.entries
            
        except Exception as e:
            logger.error(f"Error fetching RSS {url}: {e}")
            return None

    @staticmethod
    def get_entry_timestamp(entry):
        """Extract published timestamp from entry (UTC)."""
        # Try published_parsed (struct_time in UTC) -> timestamp
        if hasattr(entry, 'published_parsed') and entry.published_parsed:
            return calendar.timegm(entry.published_parsed)
        if hasattr(entry, 'updated_parsed') and entry.updated_parsed:
            return calendar.timegm(entry.updated_parsed)
        # Fallback to 0 if no date found
        return 0

    @staticmethod
    def get_entry_id(entry):
        """Extract a unique ID from an entry."""
        return entry.get('id') or entry.get('guid') or entry.get('link')

    @staticmethod
    def format_entry(entry, feed_name):
        """Format entry for Telegram message."""
        title = entry.get('title', 'No Title')
        link = entry.get('link', '')
        # summary = entry.get('summary', '') # Summary can be too long
        
        # Simple HTML formatting
        msg = f"<b>{feed_name}</b>\n\n"
        msg += f"{title}\n\n"
        msg += f"🔗 <a href=\"{link}\">阅读原文</a>"
        return msg
