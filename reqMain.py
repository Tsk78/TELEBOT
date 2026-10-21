from selenium import webdriver
import pickle
import os
import time
import random
import requests
from colorama import Fore, Style, just_fix_windows_console

just_fix_windows_console()

timeDelay = random.randint(100,300)/100
timer = time.time()

def rateLimit():
    global timeDelay
    global timer
    global count
    global countLimit 

    if time.time() - timer < timeDelay:
        time.sleep(timeDelay - (time.time() - timer))

    timer = time.time()
    timeDelay = random.randint(100, 300)/100

def request(url):
    global driver

    rateLimit()

    response = driver.get(url)
    webpage = response.text

    return webpage


#load in cookies
def startSession(loginURL):
    global driver

    if not os.path.exists("cookies.pkl"):
        driver = webdriver.Chrome()
        driver.get(loginURL)

        input("Login to this page to generate a valid cookie to access the portal: ")

        cookie = driver.get_cookies()
        cookie = {x['name']: x['value'] for x in cookie}

        # Save cookies using pickle
        with open("cookies.pkl", "wb") as file:
            pickle.dump(cookie, file)

        driver.quit()

    #start session
    driver = requests.Session()

    with open('cookies.pkl', 'rb') as f:
        loaded_cookies = pickle.load(f)

    # Assign the loaded cookies to the session
    driver.cookies.update(loaded_cookies)

# Now you can make requests using the restored session and its cookies via requew5