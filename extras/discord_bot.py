import asyncio
import json
import threading
import urllib.parse
from pathlib import Path

import discord
from discord import app_commands
from groq import Groq


# ══════════════════════════════════════════════════════════════════════════════
# CONFIGURACIÓN
# ══════════════════════════════════════════════════════════════════════════════

BASE_DIR = Path(__file__).resolve().parent.parent
DISCORD_CONFIG_PATH = BASE_DIR / "config" / "discord_config.json"
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"

# Modelos de Groq disponibles
TEXT_MODELS = {
    "llama": "llama-3.3-70b-versatile",
    "fast": "llama-3.1-8b-instant",
    "gemma": "gemma2-9b-it",
}

DEFAULT_TEXT_MODEL = "llama-3.3-70b-versatile"

# Memoria por usuario
USER_MEMORY = {}
MAX_MEMORY = 10


# ══════════════════════════════════════════════════════════════════════════════
# UTILIDADES
# ══════════════════════════════════════════════════════════════════════════════

def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _load_discord_config() -> dict:
    return _load_json(DISCORD_CONFIG_PATH)


def _load_groq_api_key() -> str:
    data = _load_json(API_CONFIG_PATH)
    return data.get("groq_api_key", "")


def _to_int_list(values):
    result = []
    for value in values or []:
        try:
            result.append(int(value))
        except Exception:
            pass
    return result


# ══════════════════════════════════════════════════════════════════════════════
# CLIENTE GROQ
# ══════════════════════════════════════════════════════════════════════════════

def _get_groq_client():
    api_key = _load_groq_api_key()
    if not api_key:
        raise ValueError("❌ No se encontró 'groq_api_key' en config/api_keys.json")
    return Groq(api_key=api_key)


# ══════════════════════════════════════════════════════════════════════════════
# MEMORIA POR USUARIO
# ══════════════════════════════════════════════════════════════════════════════

def _get_user_memory(user_id: int) -> list:
    if user_id not in USER_MEMORY:
        USER_MEMORY[user_id] = []
    return USER_MEMORY[user_id]


def _add_to_memory(user_id: int, role: str, content: str):
    memory = _get_user_memory(user_id)
    memory.append({"role": role, "content": content})
    if len(memory) > MAX_MEMORY * 2:
        USER_MEMORY[user_id] = memory[-(MAX_MEMORY * 2):]


# ══════════════════════════════════════════════════════════════════════════════
# TEXTO (Groq)
# ══════════════════════════════════════════════════════════════════════════════

def _ask_text_sync(user_text: str, user_id: int, model: str = None) -> str:
    if model is None:
        model = DEFAULT_TEXT_MODEL
    
    try:
        client = _get_groq_client()
        
        print(f"📡 Groq - Modelo: {model} | Usuario: {user_id}")
        
        # Obtener memoria del usuario
        memory = _get_user_memory(user_id)
        
        # Construir mensajes
        messages = [
            {
                "role": "system",
                "content": (
                    "You are JARVIS, Tony Stark's advanced AI assistant from Iron Man. "
                    "Be intelligent, helpful, concise, and slightly witty. "
                    "Answer clearly and professionally. "
                    "You remember previous messages in this conversation."
                )
            }
        ]
        
        # Añadir memoria
        messages.extend(memory)
        
        # Añadir mensaje actual
        messages.append({"role": "user", "content": user_text})
        
        # Llamar a Groq
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.7,
            max_tokens=2000
        )
        
        answer = response.choices[0].message.content
        
        # Guardar en memoria
        _add_to_memory(user_id, "user", user_text)
        _add_to_memory(user_id, "assistant", answer)
        
        return answer
    
    except Exception as e:
        print(f"❌ Error Groq: {e}")
        return f"❌ Error: {e}"


async def _ask_text(user_text: str, user_id: int, model: str = None) -> str:
    return await asyncio.to_thread(_ask_text_sync, user_text, user_id, model)


# ══════════════════════════════════════════════════════════════════════════════
# IMÁGENES (Pollinations - GRATIS)
# ══════════════════════════════════════════════════════════════════════════════

def _generate_image_url(prompt: str, width: int = 1024, height: int = 1024) -> str:
    """Genera URL de imagen usando Pollinations.ai (GRATIS, sin API key)"""
    encoded_prompt = urllib.parse.quote(prompt)
    url = (
        f"https://image.pollinations.ai/prompt/{encoded_prompt}"
        f"?width={width}&height={height}&nologo=true&enhance=true"
    )
    return url


# ══════════════════════════════════════════════════════════════════════════════
# INICIALIZACIÓN
# ══════════════════════════════════════════════════════════════════════════════

def init_discord_bot(jarvis=None, ui=None):
    def _runner():
        try:
            asyncio.run(run_discord_bot(jarvis=jarvis, ui=ui))
        except Exception as e:
            print(f"[Discord] ❌ Error crítico: {e}")
    
    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    print("[Discord] 🤖 Bot iniciándose en segundo plano...")


# ══════════════════════════════════════════════════════════════════════════════
# LÓGICA PRINCIPAL
# ══════════════════════════════════════════════════════════════════════════════

async def run_discord_bot(jarvis=None, ui=None):
    config = _load_discord_config()
    
    token = config.get("discord_bot_token", "")
    guild_id = config.get("guild_id")
    
    allowed_user_ids = _to_int_list(config.get("allowed_user_ids", []))
    allowed_channel_ids = _to_int_list(config.get("allowed_channel_ids", []))
    
    if not token:
        print("[Discord] ❌ Falta 'discord_bot_token' en config/discord_config.json")
        return
    
    try:
        guild_id = int(guild_id) if guild_id else None
    except Exception:
        guild_id = None
    
    intents = discord.Intents.default()
    discord_client = discord.Client(intents=intents)
    tree = app_commands.CommandTree(discord_client)
    
    def is_allowed(interaction: discord.Interaction) -> bool:
        if guild_id and interaction.guild_id != guild_id:
            return False
        if allowed_user_ids and interaction.user.id not in allowed_user_ids:
            return False
        if allowed_channel_ids and interaction.channel_id not in allowed_channel_ids:
            return False
        return True
    
    # ══════════════════════════════════════════════════════════════════════════
    # COMANDOS
    # ══════════════════════════════════════════════════════════════════════════
    
    jarvis_group = app_commands.Group(
        name="jarvis",
        description="Comandos del asistente JARVIS"
    )
    
    # ──────────────────────────────────────────────────────────────────────────
    # /jarvis ping
    # ──────────────────────────────────────────────────────────────────────────
    
    @jarvis_group.command(name="ping", description="Comprueba si JARVIS está online")
    async def ping(interaction: discord.Interaction):
        if not is_allowed(interaction):
            await interaction.response.send_message("⛔ Sin permiso.", ephemeral=True)
            return
        
        latency = round(discord_client.latency * 1000)
        await interaction.response.send_message(
            f"✅ JARVIS online. Latencia: `{latency}ms`"
        )
    
    # ──────────────────────────────────────────────────────────────────────────
    # /jarvis chat
    # ──────────────────────────────────────────────────────────────────────────
    
    @jarvis_group.command(name="chat", description="Habla con JARVIS")
    @app_commands.describe(texto="Tu pregunta o mensaje")
    async def chat(interaction: discord.Interaction, texto: str):
        if not is_allowed(interaction):
            await interaction.response.send_message("⛔ Sin permiso.", ephemeral=True)
            return
        
        print(f"💬 [{interaction.user.name}] {texto}")
        
        await interaction.response.defer(thinking=True)
        
        try:
            answer = await _ask_text(texto, interaction.user.id)
            
            if len(answer) > 1900:
                chunks = [answer[i:i+1900] for i in range(0, len(answer), 1900)]
                await interaction.followup.send(chunks[0])
                for chunk in chunks[1:]:
                    await interaction.followup.send(chunk)
            else:
                await interaction.followup.send(answer)
            
            print(f"✅ Respondido a {interaction.user.name}")
        
        except Exception as e:
            print(f"❌ Error: {e}")
            await interaction.followup.send(f"❌ Error: {e}")
    
    # ──────────────────────────────────────────────────────────────────────────
    # /jarvis imagen
    # ──────────────────────────────────────────────────────────────────────────
    
    @jarvis_group.command(name="imagen", description="Genera una imagen con IA (gratis)")
    @app_commands.describe(prompt="Descripción de la imagen")
    async def imagen(interaction: discord.Interaction, prompt: str):
        if not is_allowed(interaction):
            await interaction.response.send_message("⛔ Sin permiso.", ephemeral=True)
            return
        
        print(f"🖼️ [{interaction.user.name}] Imagen: {prompt[:50]}...")
        
        await interaction.response.defer(thinking=True)
        
        try:
            image_url = _generate_image_url(prompt)
            
            embed = discord.Embed(
                title="🖼️ Imagen generada",
                description=f"**Prompt:** {prompt}",
                color=discord.Color.blue()
            )
            embed.set_image(url=image_url)
            embed.set_footer(text=f"Generado por {interaction.user.name} | Pollinations.ai")
            
            await interaction.followup.send(embed=embed)
            print(f"✅ Imagen enviada a {interaction.user.name}")
        
        except Exception as e:
            print(f"❌ Error: {e}")
            await interaction.followup.send(f"❌ Error: {e}")
    
    # ──────────────────────────────────────────────────────────────────────────
    # /jarvis modelo
    # ──────────────────────────────────────────────────────────────────────────
    
    @jarvis_group.command(name="modelo", description="Cambia el modelo de texto")
    @app_commands.describe(nombre="Modelo: llama, fast o gemma")
    async def modelo(interaction: discord.Interaction, nombre: str):
        if not is_allowed(interaction):
            await interaction.response.send_message("⛔ Sin permiso.", ephemeral=True)
            return
        
        global DEFAULT_TEXT_MODEL
        
        nombre = nombre.lower().strip()
        
        if nombre in TEXT_MODELS:
            DEFAULT_TEXT_MODEL = TEXT_MODELS[nombre]
            await interaction.response.send_message(
                f"✅ Modelo cambiado a: `{DEFAULT_TEXT_MODEL}`"
            )
        else:
            await interaction.response.send_message(
                f"❌ Modelo no válido. Usa: `mixtral`, `llama` o `fast`"
            )
    
    # ──────────────────────────────────────────────────────────────────────────
    # /jarvis reset
    # ──────────────────────────────────────────────────────────────────────────
    
    @jarvis_group.command(name="reset", description="Borra tu memoria de conversación")
    async def reset(interaction: discord.Interaction):
        if not is_allowed(interaction):
            await interaction.response.send_message("⛔ Sin permiso.", ephemeral=True)
            return
        
        user_id = interaction.user.id
        if user_id in USER_MEMORY:
            del USER_MEMORY[user_id]
        
        await interaction.response.send_message(
            "✅ Memoria borrada. Empezamos de cero."
        )
    
    # ──────────────────────────────────────────────────────────────────────────
    # /jarvis ayuda
    # ──────────────────────────────────────────────────────────────────────────
    
    @jarvis_group.command(name="ayuda", description="Muestra los comandos disponibles")
    async def ayuda(interaction: discord.Interaction):
        if not is_allowed(interaction):
            await interaction.response.send_message("⛔ Sin permiso.", ephemeral=True)
            return
        
        embed = discord.Embed(
            title="🤖 JARVIS — Comandos",
            description="Asistente de IA multimodal (100% GRATIS con Groq + Pollinations)",
            color=discord.Color.blue()
        )
        
        embed.add_field(
            name="💬 /jarvis chat [texto]",
            value="Habla con JARVIS (con memoria de conversación).",
            inline=False
        )
        
        embed.add_field(
            name="🖼️ /jarvis imagen [prompt]",
            value="Genera una imagen con IA (totalmente gratis).",
            inline=False
        )
        
        embed.add_field(
            name="🧠 /jarvis modelo [nombre]",
            value="Cambia modelo: `mixtral` (recomendado), `llama` o `fast`",
            inline=False
        )
        
        embed.add_field(
            name="🔄 /jarvis reset",
            value="Borra tu memoria de conversación.",
            inline=False
        )
        
        embed.add_field(
            name="📡 /jarvis ping",
            value="Comprueba si el bot está online.",
            inline=False
        )
        
        embed.set_footer(text=f"Modelo actual: {DEFAULT_TEXT_MODEL}")
        
        await interaction.response.send_message(embed=embed)
    
    # ══════════════════════════════════════════════════════════════════════════
    # REGISTRO
    # ══════════════════════════════════════════════════════════════════════════
    
    if guild_id:
        guild_obj = discord.Object(id=guild_id)
        tree.add_command(jarvis_group, guild=guild_obj)
    else:
        tree.add_command(jarvis_group)
    
    @discord_client.event
    async def on_ready():
        print(f"[Discord] ✅ Bot conectado como {discord_client.user}")
        try:
            if guild_id:
                synced = await tree.sync(guild=discord.Object(id=guild_id))
                print(f"[Discord] Comandos sincronizados: {len(synced)}")
            else:
                synced = await tree.sync()
                print(f"[Discord] Comandos globales sincronizados: {len(synced)}")
        except Exception as e:
            print(f"[Discord] ❌ Error: {e}")
    
    await discord_client.start(token)


if __name__ == "__main__":
    asyncio.run(run_discord_bot())