**The Harvard Daily**

https://harvard-daily.onrender.com/

By Ethan Men and William Thai - CS50 Final Project Fall 2026

The Harvard Daily is a multi-purpose website that puts the campus information that Harvard students check everyday on one site. It's five pages show today's rotating dining hall dishes, upcoming sports games, gym and library hours (with weather and what to wear), this week's campus events, and The Crimson's most-read stories.

This website is primarily for Harvard students. All of its data is public but they all live on separate websites: HUDS, Harvard Athletics, Harvard Library, Harvard Recreation, the Harvard Gazette Events Calendar, and the Crimson. 

The site is a Flask app in Python, with plain HTML, CSS, and Javascript in the browser.

**Video url:** https://www.youtube.com/watch?v=YlAj-LQIQBI


**Requirements:**
• Python 3.12. The live site runs Python 3.12.8.
• The Python packages in requirements.txt, installed in Setup below:
    ◦ requests 2.31 or newer, for calling the data sources
    ◦ flask 3.0 or newer, the web server
    ◦ pytest 8.0 or newer, for the tests
    ◦ tzdata, time-zone data that Windows needs for Boston time
    ◦ gunicorn 22.0 or newer, the production server (not needed to run locally)
• An internet connection. The site fetches live data from the sources above.
• Optional: a Harvard Dining API key for real menus. Without one, the Dining page shows sample menus. See Configuration.

To be honest though, I don't know why you'd want to run this all on your computer when you can just go on this link to view the website: https://harvard-daily.onrender.com/

**Setup: **

1.  Get the code into a folder. From the submitted ZIP, unzip it and cd into the folder it creates. Or clone it from GitHub:

git clone https://github.com/KachowPow/HarvardDaily.git
cd HarvardDaily

2. Install the packages:

pip install -r requirements.txt

There is no database to create and nothing to compile.

**Configuration**
The site runs with no configuration at all. Every setting below is optional.

| Variable | What it does | Default |
| --- | --- | --- |
| `HUDS_API_KEY` | Your Harvard Dining API key. Without it, the Dining page shows invented sample menus and says so. | Not set |
| `HUDS_DATE_FORMAT` | The date format sent to the Dining API, if it ever changes | `%m/%d/%Y` |
| `HUDS_BASE_URL` | The Dining API address | `https://go.apis.huit.harvard.edu/ats/dining/v3` |
| `PORT` | The port the local server listens on | `8000` |
| `FLASK_DEBUG` | `1` turns on Flask's debugger and auto-reload when running locally; `0` turns it off | `1` |

**How to run:**

From the project folder type in the terminal
python app.py

The terminal prints that the server is running on http://127.0.0.1:8000. Open that address in your browser. In cs50.dev, open the forwarded port it offers.

If it runs successfully, you should see a dining page with today's date, a big heading naming the current meal, such as "Lunch," and a card for each dining hall.

**Using: **

The five pages are linked from the bar at the top of every page.

Dining (/)
1.  The page opens on whichever meal is being served now in Cambridge time. Click the meal tabs to switch, for example from Lunch to Dinner.
2.  Choose your house from the Dining hall dropdown. The site remembers it next visit. “Upperclassmen dining only” shows every house except Annenberg.
3.  Click Vegan, Vegetarian or Halal to show only matching dishes. You can combine them.
4.  Houses that serve an identical menu share one card that lists them all.
5.  Everyday items like salad bar, deli and cereal are hidden; the footer says how many. Tick Show everyday items to see them.
6.  Use the arrows beside the date to see other days. They are hidden for sample menus, which only cover one day.

   
Sports (/sports)
1.  Each sport has a card showing each team’s next game, followed by the next two weeks of games, day by day.
2.  Click a sport’s chip or card to see its whole remaining season.
3.  Filter by men’s or women’s teams, or tick home games only. The filters are saved in the address, so you can share a filtered view.
Hours (/hours)
1.  The top shows the weather now and for the next 12 hours, with advice on what to wear.
2.  Below are the week’s hours for the Malkin Athletic Center and Hemenway Gymnasium. Holiday hours are marked.
3.  Then library hours for the week, with Lamont, Widener, Cabot and the SEC library first. Search by name, or show only libraries that are open now.

   
Events (/events)
1.  The next seven days of the Harvard Gazette events calendar, day by day.
2.  Use the Category dropdown to show one kind of event. The choices come from the Gazette’s own categories for that week.
3.  Exhibitions and anything on three or more days are listed once, under “Ongoing this week”. Click any event to open its page on the Gazette calendar.

   
Crimson (/news)
The Crimson’s five most-read stories right now. Click one to read it.

**Testing:**
You may notice that theres testing files in the source code. The project has 57 automated tests, one file per data source. They use small hand-written samples instead of the internet so they pass offline. From the project folder you can run: pytest -q

You should then see every test pass.

