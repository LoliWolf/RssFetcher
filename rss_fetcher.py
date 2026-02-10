import feedparser
import cloudscraper
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

class RSSFetcher:
    def __init__(self):
        # Create a scraper instance to bypass Cloudflare
        self.scraper = cloudscraper.create_scraper(
            browser={
                'browser': 'chrome',
                'platform': 'windows',
                'desktop': True
            }
        )
    
    def fetch(self, url):
        """
        Fetch and parse RSS feed.
        Returns a list of entries (dictionaries) or None if failed.
        """
        try:
            logger.info(f"Fetching RSS from: {url}")
            # Use cloudscraper to get the content
            response = self.scraper.get(url, timeout=30)
            
            if response.status_code != 200:
                logger.warning(f"Failed to fetch {url}, status code: {response.status_code}")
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
