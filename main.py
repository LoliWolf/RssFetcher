import logging
from bot import RSSBot

if __name__ == "__main__":
    # Configure logging
    logging.basicConfig(
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        level=logging.INFO
    )
    # Set rss_fetcher logger to DEBUG for detailed error info
    logging.getLogger("rss_fetcher").setLevel(logging.DEBUG)
    logger = logging.getLogger(__name__)

    try:
        logger.info("Starting RSS Subscribe Pusher Bot...")
        bot = RSSBot()
        bot.run()
    except Exception as e:
        logger.error(f"Application failed to start: {e}")
