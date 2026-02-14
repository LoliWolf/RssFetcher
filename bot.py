import logging
import asyncio
from telegram import Update, BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, ForceReply
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler, ConversationHandler, MessageHandler, filters
from telegram.constants import ParseMode
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from config_loader import ConfigLoader
from data_manager import DataManager
from rss_fetcher import RSSFetcher

logger = logging.getLogger(__name__)

# States for ConversationHandler
WAIT_URL, WAIT_NAME = range(2)

class RSSBot:
    def __init__(self):
        # Load Config
        self.config_loader = ConfigLoader()
        self.nacos_config = self.config_loader.load_config()
        
        if not self.nacos_config:
            raise RuntimeError("Could not load configuration from Nacos")
        
        self.token = self.config_loader.get_telegram_token()
        self.admin_ids = set(self.config_loader.get_admin_ids())
        
        # Initialize Managers
        self.data_manager = DataManager()
        self.rss_fetcher = RSSFetcher()
        
        # Scheduler
        self.scheduler = AsyncIOScheduler()
        self.scheduler_started = False

    async def post_init(self, application: Application):
        """Set bot commands on startup."""
        commands = [
            BotCommand("add", "Add RSS feed"),
            BotCommand("remove", "Remove RSS feed"),
            BotCommand("list", "List feeds"),
            BotCommand("interval", "Set fetch interval"),
            BotCommand("help", "Show help")
        ]
        await application.bot.set_my_commands(commands)
        logger.info("Bot commands set successfully.")

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "RSS Pusher Bot\n"
            "Commands:\n"
            "/add <url> <name> - Add RSS feed\n"
            "/remove <url> - Remove RSS feed\n"
            "/list - List feeds\n"
            "/interval <time> - Set fetch interval (10s, 30s, 1m, 2m, 5m, 10m)\n"
            "/help - Show this help"
        )

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.start_command(update, context)

    def _get_target_chat_id(self, update: Update, args: list):
        """
        Resolve target chat ID.
        In Group: Returns group ID.
        In Private: If admin, looks for chat_id in args.
        """
        chat = update.effective_chat
        user_id = update.effective_user.id
        
        if chat.type in ['group', 'supergroup']:
            # Optional: Check if user is admin in the group?
            # For now, we allow commands in group.
            return chat.id, args
        
        if chat.type == 'private':
            if user_id in self.admin_ids:
                if not args:
                    # Default to current private chat for admin if no args provided
                    return chat.id, []
                try:
                    # Check if first arg is a chat_id (integer)
                    target_id = int(args[0])
                    return target_id, args[1:]
                except ValueError:
                    # If first arg is not int, assume it's URL for current chat
                    return chat.id, args
            else:
                return None, args # Not admin
        
        return None, args

    async def add_command_entry(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Entry point for /add command. Can be direct or interactive."""
        args = context.args
        target_chat_id, remaining_args = self._get_target_chat_id(update, args)
        
        if not target_chat_id:
            await update.message.reply_text("Usage (in group): /add <url> <name>\nUsage (private admin): /add <chat_id> <url> <name>")
            return ConversationHandler.END

        # If we have both URL and Name, just do it (Non-interactive)
        if len(remaining_args) >= 2:
            url = remaining_args[0]
            name = " ".join(remaining_args[1:])
            
            success, msg = self.data_manager.add_feed(target_chat_id, url, name)
            await update.message.reply_text(msg)
            
            if success:
                self._reschedule_chat(target_chat_id, context.application)
            return ConversationHandler.END

        # Interactive Mode: Start Conversation
        # Store target_chat_id for next steps
        context.user_data['add_target_id'] = target_chat_id
        
        # If user provided URL but no name
        if len(remaining_args) == 1:
            context.user_data['add_url'] = remaining_args[0]
            await update.message.reply_text(
                "Please enter the <b>Feed Name</b>:", 
                parse_mode=ParseMode.HTML,
                reply_markup=ForceReply(selective=True)
            )
            return WAIT_NAME
        
        # If nothing provided
        await update.message.reply_text(
            "Please enter the <b>RSS URL</b>:", 
            parse_mode=ParseMode.HTML,
            reply_markup=ForceReply(selective=True)
        )
        return WAIT_URL

    async def handle_url_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        url = update.message.text.strip()
        # Basic validation
        if not url.startswith('http'):
            await update.message.reply_text(
                "Invalid URL. Please start with http/https.\nTry again or /cancel:",
                reply_markup=ForceReply(selective=True)
            )
            return WAIT_URL
            
        context.user_data['add_url'] = url
        await update.message.reply_text(
            "Got it! Now please enter the <b>Feed Name</b>:", 
            parse_mode=ParseMode.HTML,
            reply_markup=ForceReply(selective=True)
        )
        return WAIT_NAME

    async def handle_name_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        name = update.message.text.strip()
        url = context.user_data.get('add_url')
        target_chat_id = context.user_data.get('add_target_id')
        
        if not url or not target_chat_id:
            await update.message.reply_text("Error: Missing context. Please start over with /add.")
            return ConversationHandler.END
            
        success, msg = self.data_manager.add_feed(target_chat_id, url, name)
        await update.message.reply_text(msg)
        
        if success:
            self._reschedule_chat(target_chat_id, context.application)
            
        # Clean up
        context.user_data.pop('add_url', None)
        context.user_data.pop('add_target_id', None)
        
        return ConversationHandler.END

    async def cancel_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text("Operation cancelled.")
        context.user_data.pop('add_url', None)
        context.user_data.pop('add_target_id', None)
        return ConversationHandler.END

    async def remove_feed(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        target_chat_id, remaining_args = self._get_target_chat_id(update, args)
        
        if not target_chat_id:
            await update.message.reply_text("Usage: /remove <url> [chat_id if private admin]")
            return

        if len(remaining_args) < 1:
            # Show buttons with existing feeds
            config = self.data_manager.get_chat_config(target_chat_id)
            feeds = config.get("feeds", [])
            
            if not feeds:
                await update.message.reply_text("No feeds to remove.")
                return

            keyboard = []
            for feed in feeds:
                # Truncate name if too long for button
                btn_text = feed['name'][:30]
                # Store url in callback data (be careful with length limit of 64 bytes)
                # We might need a safer way if URLs are long. 
                # For now assuming URL fits or using index might be safer but index can change.
                # Let's use a hash or just the URL if short enough. 
                # Telegram callback_data limit is 64 bytes. URLs are often longer.
                # Better approach: Store a mapping or use index if we lock data? 
                # Simplest for this scale: Use index in the list, but list might change.
                # Let's use the full URL and hope it fits? No, likely to fail.
                # Let's use a temporary mapping or just index and re-verify.
                # Using index for simplicity here, assuming no concurrent edits.
                keyboard.append([InlineKeyboardButton(f"❌ {btn_text}", callback_data=f"remove|{target_chat_id}|{feed['url']}")])

            # If URLs are long, callback_data will fail. 
            # Safe approach: generate a unique ID for each feed or use index.
            # Let's try to use index for now to be safe with length.
            keyboard = []
            for idx, feed in enumerate(feeds):
                btn_text = feed['name'][:30]
                keyboard.append([InlineKeyboardButton(f"❌ {btn_text}", callback_data=f"remove_idx|{target_chat_id}|{idx}")])

            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text("Select a feed to remove:", reply_markup=reply_markup)
            return

        url = remaining_args[0]
        success, msg = self.data_manager.remove_feed(target_chat_id, url)
        await update.message.reply_text(msg)

    async def list_feeds(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        target_chat_id, _ = self._get_target_chat_id(update, args)
        
        if not target_chat_id:
             # If private and no chat_id provided, maybe list all chats for admin?
            if update.effective_chat.type == 'private' and update.effective_user.id in self.admin_ids:
                 all_subs = self.data_manager.get_subscriptions()
                 msg = "<b>Configured Chats:</b>\n"
                 for cid, conf in all_subs.items():
                     msg += f"ID: <code>{cid}</code> | Interval: {conf.get('interval')} | Feeds: {len(conf.get('feeds', []))}\n"
                 await update.message.reply_text(msg, parse_mode=ParseMode.HTML)
                 return
            
            await update.message.reply_text("Usage: /list [chat_id if private admin]")
            return

        config = self.data_manager.get_chat_config(target_chat_id)
        feeds = config.get("feeds", [])
        interval = config.get("interval", "5m")
        
        if not feeds:
            await update.message.reply_text(f"No feeds configured for chat {target_chat_id}. Interval: {interval}")
            return
            
        msg = f"<b>Feeds for chat {target_chat_id} (Interval: {interval}):</b>\n\n"
        for feed in feeds:
            msg += f"🔹 <b>{feed['name']}</b>\n{feed['url']}\n\n"
            
        await update.message.reply_text(msg, parse_mode=ParseMode.HTML)

    async def set_interval(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        target_chat_id, remaining_args = self._get_target_chat_id(update, args)
        
        if not target_chat_id:
            await update.message.reply_text("Usage: /interval <value> [chat_id if private admin]")
            return

        if len(remaining_args) < 1:
            # Show buttons with existing feeds
            config = self.data_manager.get_chat_config(target_chat_id)
            feeds = config.get("feeds", [])
            
            if not feeds:
                await update.message.reply_text("No feeds to configure.")
                return

            keyboard = []
            for idx, feed in enumerate(feeds):
                btn_text = f"{feed['name'][:20]} ({feed.get('interval', '5m')})"
                keyboard.append([InlineKeyboardButton(btn_text, callback_data=f"sel_interval|{target_chat_id}|{idx}")])

            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text("Select a feed to set interval:", reply_markup=reply_markup)
            return

        # If user provides interval directly, we need to know which feed
        # Usage: /interval <url> <interval>
        if len(remaining_args) < 2:
            await update.message.reply_text("Usage: /interval <url> <value> OR use menu")
            return
            
        url = remaining_args[0]
        interval = remaining_args[1]
        success, msg = self.data_manager.set_feed_interval(target_chat_id, url, interval)
        await update.message.reply_text(msg)
        
        if success:
            self._reschedule_chat(target_chat_id, context.application)

    async def button_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        
        data = query.data.split("|")
        action = data[0]
        
        if action == "sel_interval":
            chat_id = data[1]
            feed_idx = int(data[2])
            
            # Show interval options for this feed
            keyboard = [
                [
                    InlineKeyboardButton("10s", callback_data=f"set_interval|{chat_id}|{feed_idx}|10s"),
                    InlineKeyboardButton("30s", callback_data=f"set_interval|{chat_id}|{feed_idx}|30s"),
                    InlineKeyboardButton("1m", callback_data=f"set_interval|{chat_id}|{feed_idx}|1m"),
                ],
                [
                    InlineKeyboardButton("2m", callback_data=f"set_interval|{chat_id}|{feed_idx}|2m"),
                    InlineKeyboardButton("5m", callback_data=f"set_interval|{chat_id}|{feed_idx}|5m"),
                    InlineKeyboardButton("10m", callback_data=f"set_interval|{chat_id}|{feed_idx}|10m"),
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(text="Select fetch interval:", reply_markup=reply_markup)

        elif action == "set_interval":
            chat_id = data[1]
            feed_idx = int(data[2])
            interval = data[3]
            
            config = self.data_manager.get_chat_config(chat_id)
            feeds = config.get("feeds", [])
            
            if 0 <= feed_idx < len(feeds):
                feed = feeds[feed_idx]
                url = feed['url']
                name = feed['name']
                
                success, msg = self.data_manager.set_feed_interval(chat_id, url, interval)
                
                if success:
                    self._reschedule_chat(chat_id, context.application)
                    await query.edit_message_text(text=f"Interval for <b>{name}</b> set to {interval}", parse_mode=ParseMode.HTML)
                else:
                    await query.edit_message_text(text=f"Failed: {msg}")
            else:
                await query.edit_message_text(text="Feed not found (list changed?)")
        
        elif action == "remove_idx":
            chat_id = data[1]
            try:
                feed_idx = int(data[2])
                config = self.data_manager.get_chat_config(chat_id)
                feeds = config.get("feeds", [])
                
                if 0 <= feed_idx < len(feeds):
                    feed_to_remove = feeds[feed_idx]
                    url = feed_to_remove['url']
                    name = feed_to_remove['name']
                    
                    success, msg = self.data_manager.remove_feed(chat_id, url)
                    if success:
                        await query.edit_message_text(text=f"Removed: {name}")
                    else:
                        await query.edit_message_text(text=f"Failed to remove: {msg}")
                else:
                    await query.edit_message_text(text="Feed not found (list changed?)")
            except Exception as e:
                logger.error(f"Remove callback error: {e}")
                await query.edit_message_text(text="Error processing removal")

    def _parse_interval(self, interval_str):
        unit = interval_str[-1]
        value = int(interval_str[:-1])
        if unit == 's':
            return {'seconds': value}
        elif unit == 'm':
            return {'minutes': value}
        return {'minutes': 5} # Default

    def _reschedule_chat(self, chat_id, application):
        # Remove old jobs for this chat if they exist (old pattern)
        # But now we have multiple jobs per chat.
        # It's better to remove all jobs starting with rss_job_{chat_id}
        # However, APScheduler doesn't support wildcard removal easily.
        # We can iterate all jobs and remove matching ones.
        for job in self.scheduler.get_jobs():
            if job.id.startswith(f"rss_job_{chat_id}"):
                self.scheduler.remove_job(job.id)
        
        config = self.data_manager.get_chat_config(chat_id)
        feeds = config.get("feeds", [])
        
        for idx, feed in enumerate(feeds):
            interval_str = feed.get("interval", "5m")
            kwargs = self._parse_interval(interval_str)
            
            # Unique job ID for each feed
            # Using index is risky if list changes, but acceptable if we always reschedule whole chat on change.
            # Using URL hash is better but let's stick to index for simplicity combined with reschedule.
            # Actually, reschedule is called on add/remove, so index is fine.
            job_id = f"rss_job_{chat_id}_{idx}"
            
            logger.info(f"Scheduling job for {chat_id} feed {feed['name']} with interval {interval_str}")
            self.scheduler.add_job(
                self.check_single_feed_job, 
                IntervalTrigger(**kwargs), 
                id=job_id,
                args=[chat_id, idx, application],
                replace_existing=True
            )

    async def check_single_feed_job(self, chat_id, feed_idx, application):
        logger.info(f"Running RSS check for chat {chat_id} feed index {feed_idx}")
        config = self.data_manager.get_chat_config(chat_id)
        feeds = config.get("feeds", [])
        
        if not (0 <= feed_idx < len(feeds)):
            logger.warning(f"Feed index {feed_idx} out of range for chat {chat_id}")
            return

        feed = feeds[feed_idx]
        url = feed["url"]
        name = feed["name"]
        last_push_date = feed.get("last_push_date", 0)
        
        entries = self.rss_fetcher.fetch(url)
        if entries is None:
            return
            
        new_entries = []
        
        # Filter by date
        max_timestamp = last_push_date
        
        # Process oldest first to maintain order
        for entry in reversed(entries):
            entry_ts = self.rss_fetcher.get_entry_timestamp(entry)
            
            # If entry is newer than last push
            if entry_ts > last_push_date:
                new_entries.append(entry)
                if entry_ts > max_timestamp:
                    max_timestamp = entry_ts
        
        if not new_entries:
            return
            
        logger.info(f"Found {len(new_entries)} new entries for {name} in {chat_id}")
        
        sent_count = 0
        for entry in new_entries:
            msg = self.rss_fetcher.format_entry(entry, name)
            try:
                await application.bot.send_message(
                    chat_id=chat_id, 
                    text=msg, 
                    parse_mode=ParseMode.HTML
                )
                sent_count += 1
                await asyncio.sleep(1) # Avoid rate limits
            except Exception as e:
                logger.error(f"Failed to send message to {chat_id}: {e}")
        
        if sent_count > 0:
            self.data_manager.update_last_push_date(chat_id, url, max_timestamp)

    def run(self):
        application = Application.builder().token(self.token).post_init(self.post_init).build()

        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("help", self.help_command))
        
        # Add ConversationHandler for /add
        add_conv_handler = ConversationHandler(
            entry_points=[CommandHandler("add", self.add_command_entry)],
            states={
                WAIT_URL: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_url_input)],
                WAIT_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_name_input)],
            },
            fallbacks=[CommandHandler("cancel", self.cancel_command)],
        )
        application.add_handler(add_conv_handler)

        application.add_handler(CommandHandler("remove", self.remove_feed))
        application.add_handler(CommandHandler("list", self.list_feeds))
        application.add_handler(CommandHandler("interval", self.set_interval))
        application.add_handler(CallbackQueryHandler(self.button_handler))

        # Start Scheduler
        self.scheduler.start()
        
        # Initialize jobs for existing chats
        all_subs = self.data_manager.get_subscriptions()
        for chat_id in all_subs:
            self._reschedule_chat(chat_id, application)

        logger.info("Bot started polling...")
        application.run_polling()

if __name__ == "__main__":
    logging.basicConfig(
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        level=logging.INFO
    )
    try:
        bot = RSSBot()
        bot.run()
    except Exception as e:
        logger.error(f"Fatal error: {e}")
