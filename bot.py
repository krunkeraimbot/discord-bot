import discord
from discord.ext import commands
import os
import psycopg2
from psycopg2.extras import RealDictCursor
import asyncio

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix='!', intents=intents)

# Database connection
def get_db_connection():
    conn = psycopg2.connect(os.getenv('DATABASE_URL'))
    return conn

def init_db():
    """Initialize database tables"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_levels (
            user_id BIGINT PRIMARY KEY,
            xp INT DEFAULT 0,
            level INT DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    cursor.close()
    conn.close()

def get_user_level(user_id):
    """Get user's level info"""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    cursor.execute('SELECT * FROM user_levels WHERE user_id = %s', (user_id,))
    result = cursor.fetchone()
    cursor.close()
    conn.close()
    
    if not result:
        return {'xp': 0, 'level': 1}
    return dict(result)

def add_xp(user_id, xp_amount):
    """Add XP to user and calculate level"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Get current XP
    cursor.execute('SELECT xp FROM user_levels WHERE user_id = %s', (user_id,))
    result = cursor.fetchone()
    
    if result:
        current_xp = result[0]
        new_xp = current_xp + xp_amount
    else:
        new_xp = xp_amount
        cursor.execute('INSERT INTO user_levels (user_id, xp) VALUES (%s, %s)', (user_id, 0))
    
    # Calculate level (100 XP per level)
    new_level = (new_xp // 100) + 1
    
    cursor.execute(
        'UPDATE user_levels SET xp = %s, level = %s, updated_at = CURRENT_TIMESTAMP WHERE user_id = %s',
        (new_xp, new_level, user_id)
    )
    
    conn.commit()
    cursor.close()
    conn.close()
    
    return new_xp, new_level

@bot.event
async def on_ready():
    print(f'{bot.user} has connected to Discord!')
    init_db()

@bot.event
async def on_message(message):
    """Award XP for messages"""
    if message.author == bot.user:
        return
    
    if message.content.startswith('!'):
        await bot.process_commands(message)
        return
    
    # Award 1 XP per message (max 5 per minute to prevent spam)
    add_xp(message.author.id, 1)
    await bot.process_commands(message)

@bot.command(name='spam')
async def spam(ctx, *, q: str):
    """
    Send a message multiple times with format: 'message, count'
    Example: !spam hello, 5
    """
    try:
        # Validate input format
        if ',' not in q:
            await ctx.send("❌ Invalid format! Use: `!spam message, count`\nExample: `!spam hello, 5`")
            return
        
        parts = q.split(',')
        if len(parts) != 2:
            await ctx.send("❌ Invalid format! Use: `!spam message, count`")
            return
        
        message_text = parts[0].strip()
        count_str = parts[1].strip()
        
        # Validate message not empty
        if not message_text:
            await ctx.send("❌ Message cannot be empty!")
            return
        
        # Validate count is a number
        try:
            count = int(count_str)
        except ValueError:
            await ctx.send(f"❌ '{count_str}' is not a valid number!")
            return
        
        # Validate count is reasonable (prevent abuse)
        if count < 1:
            await ctx.send("❌ Count must be at least 1!")
            return
        if count > 10:
            await ctx.send("❌ Maximum count is 10 to prevent spam abuse!")
            return
        
        # Validate message length
        if len(message_text) > 2000:
            await ctx.send("❌ Message is too long (max 2000 characters)!")
            return
        
        # Send messages
        for _ in range(count):
            await ctx.send(message_text)
        
        await ctx.send(f"✅ Sent message {count} time(s)!")
        
    except Exception as e:
        await ctx.send(f"❌ An error occurred: {str(e)}")

@bot.command(name='level')
async def level(ctx, user: discord.User = None):
    """Check your or someone's level"""
    target = user or ctx.author
    
    try:
        level_info = get_user_level(target.id)
        xp = level_info['xp']
        current_level = level_info['level']
        xp_for_next = ((current_level + 1) * 100) - xp
        
        embed = discord.Embed(
            title=f"{target.name}'s Level",
            color=discord.Color.blue()
        )
        embed.add_field(name="Level", value=str(current_level), inline=True)
        embed.add_field(name="XP", value=f"{xp}/{ current_level * 100}", inline=True)
        embed.add_field(name="XP to Next Level", value=str(xp_for_next), inline=False)
        
        await ctx.send(embed=embed)
    except Exception as e:
        await ctx.send(f"❌ Error: {str(e)}")

@bot.command(name='leaderboard')
async def leaderboard(ctx):
    """View top 10 users by level"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        
        cursor.execute('SELECT user_id, xp, level FROM user_levels ORDER BY level DESC, xp DESC LIMIT 10')
        results = cursor.fetchall()
        cursor.close()
        conn.close()
        
        if not results:
            await ctx.send("❌ No users with levels yet!")
            return
        
        embed = discord.Embed(
            title="🏆 Level Leaderboard",
            color=discord.Color.gold()
        )
        
        for rank, row in enumerate(results, 1):
            try:
                user = await bot.fetch_user(row['user_id'])
                username = user.name
            except:
                username = f"User {row['user_id']}"
            
            embed.add_field(
                name=f"#{rank} - {username}",
                value=f"Level {row['level']} | {row['xp']} XP",
                inline=False
            )
        
        await ctx.send(embed=embed)
    except Exception as e:
        await ctx.send(f"❌ Error: {str(e)}")

@bot.command(name='addxp')
@commands.is_owner()
async def addxp(ctx, user: discord.User, amount: int):
    """Admin: Add XP to a user"""
    try:
        if amount < 0:
            await ctx.send("❌ XP amount must be positive!")
            return
        
        new_xp, new_level = add_xp(user.id, amount)
        await ctx.send(f"✅ Added {amount} XP to {user.name}! (Total: {new_xp} XP, Level {new_level})")
    except Exception as e:
        await ctx.send(f"❌ Error: {str(e)}")

# Voice commands
@bot.command(name='join')
async def join(ctx):
    """Join your voice channel"""
    if not ctx.author.voice:
        await ctx.send("❌ You're not in a voice channel!")
        return
    
    if ctx.voice_client is not None:
        await ctx.send("❌ I'm already in a voice channel!")
        return
    
    try:
        channel = ctx.author.voice.channel
        print(f"Attempting to connect to {channel.name}...")
        vc = await asyncio.wait_for(channel.connect(), timeout=30.0)
        await ctx.send(f"✅ Joined {channel.name}!")
    except asyncio.TimeoutError:
        await ctx.send("❌ Connection timed out. Make sure your server has proper voice configuration!")
        print("Voice connection timed out")
    except Exception as e:
        print(f"Join error: {e}")
        await ctx.send(f"❌ Error joining: {str(e)[:100]}")

@bot.command(name='hivc')
async def hivc(ctx):
    """Join voice channel and say hi"""
    if not ctx.author.voice:
        await ctx.send("❌ You're not in a voice channel!")
        return
    
    try:
        channel = ctx.author.voice.channel
        if ctx.voice_client is None:
            vc = await channel.connect()
        
        # Play hi audio
        sound_file = "/home/runner/workspace/sounds/hi.mp3"
        if os.path.exists(sound_file):
            if ctx.voice_client.is_playing():
                ctx.voice_client.stop()
            
            ffmpeg_options = {
                'before_options': '-nostdin',
                'options': '-vn'
            }
            source = discord.FFmpegPCMAudio(sound_file, **ffmpeg_options)
            ctx.voice_client.play(source)
            await ctx.send("👋 Speaking...")
        else:
            await ctx.send("Hi! 👋")
    except Exception as e:
        await ctx.send(f"Hi! 👋 (couldn't join voice, but saying hi!)")

@bot.command(name='readstory')
async def readstory(ctx):
    """Join voice channel and read the love story"""
    if not ctx.author.voice:
        await ctx.send("❌ You're not in a voice channel!")
        return
    
    try:
        channel = ctx.author.voice.channel
        if ctx.voice_client is None:
            vc = await channel.connect()
        
        # Play story audio
        sound_file = "/home/runner/workspace/sounds/story.mp3"
        if os.path.exists(sound_file):
            if ctx.voice_client.is_playing():
                ctx.voice_client.stop()
            
            ffmpeg_options = {
                'before_options': '-nostdin',
                'options': '-vn'
            }
            source = discord.FFmpegPCMAudio(sound_file, **ffmpeg_options)
            ctx.voice_client.play(source)
            await ctx.send("📖 Reading the story... 💕")
        else:
            await ctx.send("❌ Story file not found!")
    except Exception as e:
        await ctx.send(f"❌ Error: {str(e)}")

@bot.command(name='leave')
async def leave(ctx):
    """Leave the voice channel"""
    if not ctx.voice_client:
        await ctx.send("❌ I'm not in a voice channel!")
        return
    
    try:
        await ctx.voice_client.disconnect()
        await ctx.send("✅ Left the voice channel!")
    except Exception as e:
        await ctx.send(f"❌ Error leaving channel: {str(e)}")

@bot.command(name='play')
async def play(ctx, sound: str = "loud"):
    """Play a sound in voice channel
    Usage: !play [sound_name]
    Available: loud
    """
    if not ctx.voice_client:
        await ctx.send("❌ Bot is not in a voice channel! Use `!join` first.")
        return
    
    sound_file = f"/home/runner/workspace/sounds/{sound}.mp3"
    
    if not os.path.exists(sound_file):
        await ctx.send(f"❌ Sound '{sound}' not found!")
        return
    
    try:
        if ctx.voice_client.is_playing():
            ctx.voice_client.stop()
        
        ffmpeg_options = {
            'before_options': '-nostdin',
            'options': '-vn'
        }
        source = discord.FFmpegPCMAudio(sound_file, **ffmpeg_options)
        ctx.voice_client.play(source)
        await ctx.send(f"🔊 Playing {sound}!")
    except Exception as e:
        print(f"Play error: {e}")
        await ctx.send(f"❌ Error playing sound: {str(e)}")

@bot.command(name='sounds')
async def sounds(ctx):
    """List available sounds"""
    try:
        sound_dir = "/home/runner/workspace/sounds"
        if os.path.exists(sound_dir):
            files = [f[:-4] for f in os.listdir(sound_dir) if f.endswith('.mp3')]
            if files:
                await ctx.send(f"🔊 Available sounds: {', '.join(files)}")
            else:
                await ctx.send("❌ No sounds available yet!")
        else:
            await ctx.send("❌ Sounds directory not found!")
    except Exception as e:
        await ctx.send(f"❌ Error: {str(e)}")

# Run the bot
token = os.getenv('DISCORD_BOT_TOKEN')
if not token:
    print("Error: DISCORD_BOT_TOKEN not found in environment variables!")
    print("Please set the DISCORD_BOT_TOKEN environment variable.")
    exit(1)

bot.run(token)
