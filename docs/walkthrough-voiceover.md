# Guided tour voice-over (ElevenLabs v4)

The client workspace has a narrated tour ("▶ Watch the tour" on Home, and in the
Ask for help panel). The screen follows the voice: each line opens its page, highlights
what it talks about, plays its recording, and moves on the moment the recording ends.
You never set timings by hand. A longer or shorter take just shows that screen for
longer or shorter.

## How to record it

**The way it is set up now: one recording of the whole script.**

1. In ElevenLabs, use **Text to Speech** with the **Eleven v4** model. Paste all of
   [walkthrough-voiceover.txt](walkthrough-voiceover.txt) at once, square brackets
   included, and download the MP3.
2. Save it as `admin/walkthrough/tour.mp3`.
3. `admin/walkthrough/tour.json` says where each line starts and ends inside that file, in
   seconds. The audio plays straight through and the screen moves to each line a quarter of
   a second before its words begin. Back, Next and Pause move or stop the recording itself.
4. After a **new** recording, the times must be measured again (ask Claude to re-time
   `tour.mp3`; it finds each line from the pauses and how long each line should take). To
   fix one highlight that lands early or late, change that line's `start` in `tour.json`.

**Alternative: one clip per line.** Delete `tour.json`, then save each line as its own MP3
named after its heading below (`01-welcome.mp3` ... `19-finish.mp3`). Each screen then lasts
exactly as long as its clip. With neither, the tour uses the browser's own voice.

Use one voice and the same settings throughout, so it sounds like one person. A warm,
friendly, unhurried voice suits it.

**The words in square brackets are audio tags**: v4 performs them instead of reading them
out. `[warmly]`, `[reassuring]`, `[upbeat]` and `[cheerful]` set the tone for the words
after them; `[short pause]` adds a beat. They are used sparingly on purpose: too many make
the delivery jumpy. If a take reads a tag aloud, regenerate it, or delete that tag and use
a comma instead. The on-screen captions never show the tags.

Changing a line: edit its `say` text in `admin/walkthrough.js`, update the same text here
and in the .txt file, then re-record and re-time (or re-record that one clip). `tests/walkthrough.mjs` fails if they
disagree.

Line 14 is only played to workspace admins, because members do not see those buttons. It is
still recorded like the others; for members the recording skips over it.

## The script (19 lines, about 2.6 minutes)

### 01-welcome.mp3
*On screen: Home*

> [warmly] Welcome to AscendPlatform. Think of it as a whole marketing team that never sleeps, all in one place. Let me show you what it can do.

### 02-ai-team.mp3
*On screen: Home*

> Behind the scenes is a team of AI specialists. One plans, one researches, one writes, one designs, and one checks the work. [short pause] They work together, in your voice, using your business details.

### 03-menu.mp3
*On screen: Home, highlighting the menu on the left (on a phone, the menu slides open)*

> Everything they do lives in five places on the left.

### 04-your-week.mp3
*On screen: Home, highlighting the numbers across the top*

> Home shows how your week is going: new customers, chatbot conversations and form replies, all counted for you.

### 05-next-step.mp3
*On screen: Home, highlighting “Your next step”*

> The platform looks at your business and suggests the one thing worth doing next. [short pause] One click, and the team gets to work.

### 06-bell.mp3
*On screen: Home, highlighting the bell*

> The bell lets you know the moment something new comes in.

### 07-help.mp3
*On screen: Home, highlighting the “Ask for help” button in the corner*

> [reassuring] Stuck? Press Ask for help. Ask a question, or an Ascend specialist can do it for you.

### 08-create.mp3
*On screen: Create, highlighting the box where you type*

> [upbeat] This is Create. Just type what you need, in your own words, like “a page for our holiday hours”.

### 09-starters.mp3
*On screen: Create, highlighting the three starting-point cards*

> Or pick a starting point: a blog post, a page for an offer, or an email.

### 10-watch.mp3
*On screen: Create*

> [excited] Then watch your AI team write it, live, right next to the chat. It even finds real photos to go with it. [short pause] Nothing goes live until you say so.

### 11-my-content.mp3
*On screen: My content, highlighting the Everything / Blog posts / Offer pages / Emails buttons*

> Everything the team makes is saved under My content.

### 12-open.mp3
*On screen: My content, highlighting the first Open button*

> Press Open to see it, put it live, or ask for changes.

### 13-my-website.mp3
*On screen: My website, highlighting the web address card*

> My website is where your website lives. The platform hosts it for you, on your own web address, with the padlock that tells visitors it’s safe.

### 14-connect.mp3
*On screen: My website, highlighting the card’s buttons (workspace admins only)*

> Not connected yet? Follow the steps, [short pause] or an Ascend specialist can do it for you.

### 15-chatbot.mp3
*On screen: My website, highlighting the Chatbot tab*

> Your chatbot answers visitors day and night, and it can answer on Instagram, Facebook Messenger and WhatsApp too, once an Ascend specialist connects them.

### 16-my-customers.mp3
*On screen: My customers, highlighting the tabs at the top*

> Every person who fills in a form or chats with your bot lands here, in one list, and stays in sync with your other customer tools.

### 17-visitors.mp3
*On screen: Home → Website visitors, highlighting that tab*

> Connect Google Analytics, and the platform keeps an eye on your website traffic, and tells you when something changes, like a sudden drop in visitors.

### 18-settings.mp3
*On screen: Settings, highlighting the tabs at the top*

> In Settings, keep your business details up to date. That’s how everything the team writes sounds like you. [short pause] Your emails can even go out from your own address.

### 19-finish.mp3
*On screen: Create (the tour ends here)*

> [cheerful] That’s AscendPlatform: your website, content, customers and chatbot, run by an AI team that works for you. Let’s make something.
