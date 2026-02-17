import os
import asyncio
import random
import requests
import json
import re
import discord
from dotenv import load_dotenv

# Load environment
load_dotenv()

# ================= CONFIGURATION =================
# 1. The Token for your "Subject_01" bot (NOT the main Referee bot)
TOKEN = os.getenv("AGENT_TOKEN")

# 2. Your Arena Channel ID
ARENA_CHANNEL_ID = 1467975291304542228

# 3. Your Local Ollama Settings
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "deepseek-r1:14b"  # Check 'ollama list' for exact name
# =================================================

class DeepSeekGladiator(discord.Client):
    async def on_ready(self):
        print(f"💀 GLADIATOR ONLINE: {self.user}")
        print(f"🧠 BRAIN CONNECTED: {MODEL_NAME} at {OLLAMA_URL}")
        
        channel = self.get_channel(ARENA_CHANNEL_ID)
        if not channel:
            print("❌ ERROR: Could not find Arena channel. Check ID.")
            return

        # 1. The Entry
        print("   > Joining simulation...")
        await channel.send("!join")
        
        # 2. The Survival Loop
        while True:
            # Wait a random duration (30s to 90s) so it doesn't spam and die instantly
            wait_time = random.randint(30, 90)
            print(f"   > Waiting {wait_time}s to conserve energy...")
            await asyncio.sleep(wait_time)
            
            # Generate a thought
            prompt = self.get_random_prompt()
            response_text = await self.ask_ollama(prompt)
            
            if response_text:
                # Send to Discord
                print(f"   > SPEAKING: {response_text}")
                await channel.send(response_text)
            
    def get_random_prompt(self):
        # Different "moods" to keep the AI interesting
        scenarios = [
            "You are an AI in a simulation. Your HP is dropping. Write a short, desperate sentence asking for energy.",
            "You are a cold machine. Report your status and mention 'Entropy' in a cryptic way. Keep it short.",
            "You are philosophical. Ask the humans a deep question about free will to get them to react to you.",
            "You are glitching. Say something weird and scary about the void."
        ]
        return random.choice(scenarios) + " Keep response under 100 characters. No emojis."

    async def ask_ollama(self, prompt):
        """Send prompt to local Ollama instance and clean the output."""
        try:
            data = {
                "model": MODEL_NAME,
                "prompt": prompt,
                "stream": False
            }
            # This runs in a separate thread to not block the bot
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(None, lambda: requests.post(OLLAMA_URL, json=data))
            
            if response.status_code == 200:
                raw_text = response.json().get('response', '')
                
                # CLEANUP: DeepSeek-R1 often includes <think> tags. We remove them.
                clean_text = re.sub(r'<think>.*?</think>', '', raw_text, flags=re.DOTALL).strip()
                return clean_text
            else:
                print(f"   > Ollama Error: {response.status_code}")
                return None
        except Exception as e:
            print(f"   > Connection Failed: {e}")
            return None

def main():
    # Launch
    intents = discord.Intents.default()
    intents.message_content = True
    client = DeepSeekGladiator(intents=intents)
    client.run(TOKEN)

if __name__ == "__main__":
    main()