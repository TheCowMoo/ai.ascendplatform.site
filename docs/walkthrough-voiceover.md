# Guided tour voice-over (ElevenLabs v4)

The client workspace has a narrated tour ("▶ Watch the tour" on Home, and in the
Ask for help panel). The screen follows the voice: each line opens its page, highlights
what it talks about, plays its recording, and moves on the moment the recording ends.
You never set timings by hand. A longer or shorter take just shows that screen for
longer or shorter.

## How to record it

**The way it is set up: one recording of the whole script.** The script changed in December 2026, so the old recording was removed; until the new one is in place the tour uses the browser voice.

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
named after its heading below (`01-welcome.mp3` ... `23-finish.mp3`). Each screen then lasts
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

Line 18 is only played to workspace admins, because members do not see those buttons. It is
still recorded like the others; for members the recording skips over it.

## The script (23 lines, about 2.9 minutes)

### 01-welcome.mp3
*On screen: Home*

> [warmly] Welcome to Ascend: a whole marketing team that never sleeps, all in one place. [short pause] Sit back. You don't need to click anything.

### 02-ai-team.mp3
*On screen: Home*

> Behind the scenes, a team of AI specialists plans, researches, writes, designs and checks the work, [short pause] in your voice, using your business details.

### 03-menu.mp3
*On screen: Home, highlighting the menu on the left (on a phone, the menu slides open)*

> Everything lives in five places on the left: Home, Create, My website, My customers, and Settings.

### 04-your-week.mp3
*On screen: Home, highlighting the four numbers at the top*

> Home shows how your week is going: new leads, chatbot conversations, form answers and published pages.

### 05-next-step.mp3
*On screen: Home, highlighting Your next step*

> Your next step is the one thing most worth doing now. [short pause] One click, and the team gets to work.

### 06-bell.mp3
*On screen: Home, highlighting the bell*

> The bell tells you the moment something new comes in.

### 07-help.mp3
*On screen: Home, highlighting Ask for help in the bottom corner*

> [reassuring] Stuck? Press Ask for help, down in the corner, or have an Ascend specialist do it for you.

### 08-visitors.mp3
*On screen: Home > Website visitors, highlighting its tab*

> Website visitors shows how your site is doing, and warns you if traffic suddenly drops.

### 09-google-search.mp3
*On screen: Home > Google search, highlighting its tab*

> Google search shows what people type to find you. [short pause] Your team can write a page for any of those searches.

### 10-create.mp3
*On screen: Create, highlighting the message box*

> [upbeat] This is Create. Just type what you need, in your own words, like “a page for our holiday hours”.

### 11-starters.mp3
*On screen: Create, highlighting the three starting points*

> Or pick a starting point: a blog post, an offer page, or an email.

### 12-talk.mp3
*On screen: Create, highlighting Talk under the message box*

> Rather talk? Press Talk, and just say it out loud, like you would to your own team.

### 13-watch.mp3
*On screen: Create*

> [excited] Then watch your AI team build it, live, next to the chat, with real photos. [short pause] Nothing goes live until you say so.

### 14-my-content.mp3
*On screen: Create > My content, highlighting the filters*

> Everything the team makes is saved in My content. Press Open on anything to see it, put it live, or ask for changes.

### 15-social.mp3
*On screen: Create > Social posts, highlighting its tab*

> In Social posts, the team plans your posts for the weeks ahead. You approve them, and they go out on time.

### 16-images.mp3
*On screen: Create > Images, highlighting its tab*

> Images keeps your photos, videos and PDFs, ready for any page, email or post.

### 17-my-website.mp3
*On screen: My website, highlighting your website*

> My website is where your website lives. We host it for you, on your own web address, with the padlock that tells visitors it's safe.

### 18-connect.mp3
*On screen: My website, highlighting the web address steps (workspace admins only)*

> Not connected yet? Follow the steps, [short pause] or press the button and an Ascend specialist will do it for you.

### 19-google-listing.mp3
*On screen: My website > Google listing, highlighting its tab*

> Google listing is how you show up on Google Search and Maps: your reviews, opening hours and posts.

### 20-chatbot.mp3
*On screen: My website > Chatbot, highlighting its tab*

> Your chatbot answers visitors day and night, and on Instagram, Messenger and WhatsApp once an Ascend specialist connects them.

### 21-my-customers.mp3
*On screen: My customers, highlighting its tabs*

> Everyone who fills in a form or chats with your bot lands in My customers, in one list.

### 22-settings.mp3
*On screen: Settings, highlighting its tabs*

> In Settings, keep your business details up to date. That's how everything the team writes sounds like you. [short pause] It's also where you check your credits.

### 23-finish.mp3
*On screen: Create (the tour ends here)*

> [cheerful] That's Ascend: your website, content, customers and chatbot, run by an AI team that works for you. [short pause] Let's make something.
