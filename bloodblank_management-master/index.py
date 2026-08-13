from flask import Flask, render_template, request, redirect, url_for, flash, session, g
from twilio.rest import Client
from werkzeug.utils import secure_filename
import os
import csv
import logging
import sqlite3

try:
    import mysql.connector
    mysql_connector_available = True
except ImportError:
    mysql_connector_available = False

app = Flask(__name__)
logging.basicConfig(level=logging.DEBUG)
# Use a simple secret for development — change for production
app.config['SECRET_KEY'] = 'dev_secret_key_please_change'

sqlite_db_path = os.path.join(app.root_path, 'bloodbank.db')

db_config = {
    'host': 'localhost',
    'user': 'root',
    'passwd': '',
    'database': 'bloodbank'
}

def init_sqlite_db(conn):
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS donor (
        sno INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT,
        phno TEXT,
        blood_group TEXT,
        weight TEXT,
        gender TEXT,
        dob TEXT,
        address TEXT,
        adharno TEXT UNIQUE,
        status INTEGER DEFAULT 1
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS admin (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        Username TEXT UNIQUE,
        password TEXT
    )""")
    cur.execute("SELECT 1 FROM admin WHERE Username=?", ("BloodLink",))
    if cur.fetchone() is None:
        cur.execute("INSERT INTO admin (Username, password) VALUES (?, ?)", ("BloodLink", "Blood2026!"))
    conn.commit()

class DBCursorWrapper:
    def __init__(self, cursor, db_type):
        self.cursor = cursor
        self.db_type = db_type

    def execute(self, query, params=None):
        if self.db_type == 'sqlite':
            query = query.replace('%s', '?')
        if params is None:
            return self.cursor.execute(query)
        return self.cursor.execute(query, params)

    def executemany(self, query, param_list):
        if self.db_type == 'sqlite':
            query = query.replace('%s', '?')
        return self.cursor.executemany(query, param_list)

    def fetchall(self):
        return self.cursor.fetchall()

    def fetchone(self):
        return self.cursor.fetchone()

    def __iter__(self):
        return iter(self.cursor)

    def __getattr__(self, name):
        return getattr(self.cursor, name)


def init_sqlite_connection():
    try:
        conn = sqlite3.connect(sqlite_db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        init_sqlite_db(conn)
        return conn
    except Exception as exc:
        app.logger.error('SQLite initialization failed: %s', exc)
        return None


def render_db_error(message=None):
    return render_template('db_error.html', message=message or 'Database is unavailable. Please contact the administrator.'), 503


def get_connection():
    if getattr(g, 'db', None) is None:
        if mysql_connector_available:
            try:
                g.db = mysql.connector.connect(**db_config)
                g.db_type = 'mysql'
                app.logger.info('Connected to MySQL database.')
            except Exception as exc:
                app.logger.warning('MySQL unavailable, switching to SQLite fallback: %s', exc)
                g.db = init_sqlite_connection()
                g.db_type = 'sqlite' if g.db is not None else None
        else:
            app.logger.warning('mysql.connector is not installed; using SQLite fallback.')
            g.db = init_sqlite_connection()
            g.db_type = 'sqlite' if g.db is not None else None
    return g.db


def ensure_db():
    return get_connection()


def get_db_cursor():
    conn = ensure_db()
    if conn is None:
        return None, None
    cur = conn.cursor()
    return conn, DBCursorWrapper(cur, getattr(g, 'db_type', 'sqlite'))


@app.teardown_appcontext
def close_db(exception):
    db = getattr(g, 'db', None)
    if db is not None:
        db.close()


@app.route("/login",methods=['GET','POST'])
def login():
    if request.method == "POST":
        Username = request.form['Username']
        Password = request.form['Password']
        app.logger.debug(f"Login attempt Username={Username} Password_len={len(Password)}")
        if Username == 'BloodLink' and Password == 'Blood2026!':
            session['loggedin'] = True
            session['username'] = Username
            session.permanent = True
            flash("Login Successfully")
            return redirect(url_for('home'))
        conn, cur = get_db_cursor()
        if cur is None:
            return render_db_error('Database unavailable. Cannot verify admin credentials at this time.')
        cur.execute("""select * from admin where Username=%s and password=%s""", (Username, Password))
        data = cur.fetchall()
        if data:
            session['loggedin'] = True
            session['username'] = Username
            session.permanent = True
            flash("Login Successfully")
            return redirect(url_for('home'))
        flash("Incorrect Username or Password")
    return render_template("login.html")


@app.route("/")
@app.route("/bloodbank")
def bloodbank():
    return render_template("bloodbank.html")



@app.route("/home")
def home():
    conn = get_connection()
    if conn is None:
        return render_db_error('Database unavailable. Unable to load dashboard.')
    data = []
    cur = conn.cursor()
    cur.execute("select count(*) from donor where status=1")
    data = cur.fetchall()
    return render_template("index.html",data=data)


@app.route("/register",methods=['GET','POST'])
def register():
    if not session.get('loggedin'):
        flash('Please login first to register donors.')
        return redirect(url_for('login'))

    if request.method == "POST":
        name = request.form['name']
        email = request.form['email']
        phno = request.form['phno']
        blood_group = request.form['blood_group']
        weight = request.form['weight']
        gender = request.form['gender']
        dob = request.form['dob']
        address = request.form['address']
        adharno = request.form['adharno']
        conn, mycur = get_db_cursor()
        if mycur is None:
            return render_db_error('Database unavailable. Unable to register donors at this time.')
        mycur.execute("select * from donor where adharno=%s", (adharno,))
        data = mycur.fetchall()
        if len(data) == 0:
            mycur.execute("""insert into donor(name,email,phno,blood_group,weight,gender,dob,address,adharno)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (name,email,phno,blood_group,weight,gender,dob,address,adharno))
            conn.commit()
            flash("Registered Successfully")
        else:
            flash("Already Registered")
        return redirect(url_for('register'))
    return render_template("register.html")



@app.route("/view",methods=['GET','POST'])
def view():
    if not session.get('loggedin'):
        flash('Please login to view donors.')
        return redirect(url_for('login'))

    conn, cur = get_db_cursor()
    if cur is None:
        return render_db_error('Database unavailable. Unable to load active donors.')
    cur.execute("select * from donor where status=1")
    data = cur.fetchall()
    return render_template("view.html",data=data)


@app.route("/delete",methods=['GET','POST'])
def delete():
    if not session.get('loggedin'):
        flash('Please login to delete donors.')
        return redirect(url_for('login'))
    if request.method == "POST":
        id = request.form['delete']
        conn, cur = get_db_cursor()
        if cur is None:
            return render_db_error('Database unavailable. Unable to delete donor.')
        cur.execute("delete from donor where sno=%s", (id,))
        conn.commit()
        flash("Deleted Successfully")
        return redirect(url_for('view'))


@app.route("/edit",methods=['GET','POST'])
def edit():
    if not session.get('loggedin'):
        flash('Please login to edit donors.')
        return redirect(url_for('login'))
    if request.method == "POST":
        id = request.form['edit']
        conn, cur = get_db_cursor()
        if cur is None:
            return render_db_error('Database unavailable. Unable to load donor details.')
        cur.execute("select * from donor where sno=%s", (id,))
        data = cur.fetchall()
        return render_template("edit.html",data=data)


@app.route("/update",methods=['GET','POST'])
def update():
    if not session.get('loggedin'):
        flash('Please login to update donor details.')
        return redirect(url_for('login'))
    if request.method == "POST":
        id = request.form['id']
        name = request.form['name']
        email = request.form['email']
        phno = request.form['phno']
        blood_group = request.form['blood_group']
        weight = request.form['weight']
        gender = request.form['gender']
        dob = request.form['dob']
        address = request.form['address']
        adharno = request.form['adharno']
        conn, mycur = get_db_cursor()
        if mycur is None:
            return render_db_error('Database unavailable. Unable to update donor details.')
        mycur.execute("""update donor set name=%s,
            email=%s,phno=%s,blood_group=%s,weight=%s,gender=%s,dob=%s,address=%s,adharno=%s where sno=%s""",
            (name,email,phno,blood_group,weight,gender,dob,address,adharno,id))
        conn.commit()
        return redirect(url_for('view'))
	

@app.route("/view2",methods=['GET','POST'])
def view2():
    conn, cur = get_db_cursor()
    if cur is None:
        return render_db_error('Database unavailable. Unable to load donor search options.')
    cur.execute("select distinct blood_group from donor where status=1")
    data = cur.fetchall()
    return render_template("select.html",data=data)


@app.route("/viewselected",methods=['GET','POST'])
def viewselected():
    blood_group = request.form['blood_group']
    conn, cur = get_db_cursor()
    if cur is None:
        return render_db_error('Database unavailable. Unable to load donor search results.')
    cur.execute("select * from donor where blood_group=(%s) and status=1",(blood_group,))
    data = cur.fetchall()
    return render_template("view2.html",data=data)


@app.route("/viewall",methods=['GET','POST'])
def viewall():
    conn, cur = get_db_cursor()
    if cur is None:
        return render_db_error('Database unavailable. Unable to load donor list.')
    cur.execute("select * from donor where status=1")
    data = cur.fetchall()
    return render_template("view2.html",data=data)


@app.route("/send",methods=['GET','POST'])
def send():
    if request.method == "POST":
        id = request.form['send']
        conn, mycur = get_db_cursor()
        if mycur is None:
            return render_db_error('Database unavailable. Unable to send SMS to donor.')
        mycur.execute("select phno from donor where sno=%s", (id,))
        row = mycur.fetchone()
        if row is None:
            flash("Donor phone number not found")
            return redirect(url_for("view2"))
        phno = row[0]

        account_sid = 'xxxxxxxxxxxxxxxxxxx'
        auth_token = 'xxxxxxxxxxxxxxxxxxxxx'
        if account_sid.startswith('xxxxxxxx') or auth_token.startswith('xxxxxxxx'):
            flash("SMS service is not configured in this offline copy")
            return redirect(url_for("view2"))

        client = Client(account_sid, auth_token)
 
        message = client.messages.create(
                from_='xxxxxxxxxxxx',
                body='hi donor..! There is an urgent need of blood of your group. Kindly help us. Looking forward for your help',
                to='+91' + str(phno)
            )
        if message.sid:
            flash("Message sent successfully")
        return redirect(url_for("view2"))

@app.route("/logout")
def logout():
    session.pop('loggedin', None)
    session.pop('username', None)
    flash("Logged out successfully")
    return redirect(url_for('login'))



@app.route("/hold",methods=['GET','POST'])
def hold():
    if not session.get('loggedin'):
        flash('Please login to update donor status.')
        return redirect(url_for('login'))
    if request.method == "POST":
        id = request.form['hold']
        conn, cur = get_db_cursor()
        if cur is None:
            return render_db_error('Database unavailable. Unable to update donor status.')
        cur.execute("update donor set status=0 where sno=%s", (id,))
        conn.commit()
        return redirect(url_for('view'))


@app.route("/activate",methods=['GET','POST'])
def activate():
    if not session.get('loggedin'):
        flash('Please login to activate donors.')
        return redirect(url_for('login'))
    if request.method == "POST":
        id = request.form['hold']
        conn, cur = get_db_cursor()
        if cur is None:
            return render_db_error('Database unavailable. Unable to activate donor.')
        cur.execute("update donor set status=1 where sno=%s", (id,))
        conn.commit()
        return redirect(url_for('inactive'))


@app.route("/inactive",methods=['GET','POST'])
def inactive():
    if not session.get('loggedin'):
        flash('Please login to view inactive donors.')
        return redirect(url_for('login'))

    conn, cur = get_db_cursor()
    if cur is None:
        return render_db_error('Database unavailable. Unable to load inactive donors.')

    cur.execute("select * from donor where status=0")
    data = cur.fetchall()
    return render_template('inactive.html',data=data)



if __name__=="__main__":
	app.run(host='127.0.0.1', port=5000, debug=True)
