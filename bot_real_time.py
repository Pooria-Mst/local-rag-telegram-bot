import asyncio
import subprocess

import httpx
import requests
from ddgs import DDGS
from telegram import Update
from telegram.ext import ApplicationBuilder, ContextTypes, MessageHandler, CommandHandler, filters

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "llama3.2"


# --- Web search ---
def search_the_internet(query):
    """Return the text of the top 3 DuckDuckGo results for the query."""
    try:
        with DDGS() as ddgs:
            search_results = ddgs.text(query, max_results=3)
            snippets = [r.get('body', '') for r in search_results if 'body' in r]

            if not snippets:
                return "No search results were found."
            return "\n".join(snippets)
    except Exception as e:
        print(f"Search error: {e}")
        return "Web search failed, so no search results are available."


# --- Local LLM call ---
def query_ollama(prompt):
    """Search the web for the prompt, add the results as context, and ask the local model."""
    print(f"Searching the web for: {prompt}")
    live_internet_data = search_the_internet(prompt)

    system_instruction = (
        "You are a helpful assistant running locally with access to live web search results. "
        "Use the following web snippets to give an accurate, up-to-date answer. "
        "If the snippets are missing or unrelated, answer from your own knowledge. "
        "Always reply in the same language the user writes in.\n\n"
        f"Live Web Context:\n{live_internet_data}"
    )

    full_prompt = f"{system_instruction}\n\nUser's question: {prompt}"

    data = {
        "model": MODEL_NAME,
        "prompt": full_prompt,
        "stream": False
    }

    try:
        response = requests.post(OLLAMA_URL, json=data, timeout=60)
        return response.json()['response']
    except Exception as e:
        return f"Could not get a response from the local Ollama server: {e}"


# --- /update command ---
async def update_model(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🔄 Checking for model updates... please wait.")
    try:
        # Run the download in a worker thread so the bot keeps answering other messages.
        process = await asyncio.to_thread(
            subprocess.run, ["ollama", "pull", MODEL_NAME], capture_output=True, text=True
        )
        if process.returncode == 0:
            await update.message.reply_text("✅ Llama 3.2 (3B) is up to date.")
        else:
            await update.message.reply_text("❌ Update failed.")
    except Exception as e:
        await update.message.reply_text(f"⚠️ Error: {e}")


# --- Message handler ---
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text
    print(f"Message received: {user_text}")

    # Show "typing..." in Telegram while the bot searches and generates.
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='typing')

    # Search and generation are blocking calls, so run them in a worker thread.
    # This keeps the bot responsive to other users while one answer is generated.
    ai_response = await asyncio.to_thread(query_ollama, user_text)
    await update.message.reply_text(ai_response)


# --- Start the bot ---
if __name__ == '__main__':
    # Replace with your bot token from @BotFather. Never commit a real token.
    TOKEN = 'YOUR TOKEN'

    from telegram.request import HTTPXRequest

    bot_request = HTTPXRequest(
        connection_pool_size=8,
        connect_timeout=30.0,
        read_timeout=30.0,
    )

    # Force IPv4: binding to 0.0.0.0 avoids IPv6 connection stalls on some home ISPs.
    bot_request._client = httpx.AsyncClient(
        transport=httpx.AsyncHTTPTransport(local_address="0.0.0.0"),
        timeout=httpx.Timeout(30.0)
    )

    application = (
        ApplicationBuilder()
        .token(TOKEN)
        .request(bot_request)
        .concurrent_updates(True)  # handle messages from several users at the same time
        .build()
    )

    application.add_handler(CommandHandler("update", update_model))
    application.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))

    print("Bot is running (IPv4, with live web search)...")
    application.run_polling()
