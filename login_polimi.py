# login_polimi_2fa.py
import os
import time
from typing import Any, Dict

import pyotp
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

def _str_to_bool(value: str) -> bool:
    return value.lower() in {"1", "true", "yes", "on"}


# -------- CONFIGURE --------
BASE_URL = os.environ.get("POLIMI_BASE_URL", "https://login.360welfare.it/index.php?E=1")
USERNAME = os.environ.get("POLIMI_USERNAME", "")
PASSWORD = os.environ.get("POLIMI_PASSWORD", "")
TOTP_SECRET = os.environ.get("POLIMI_TOTP_SECRET", "")
HEADLESS = _str_to_bool(os.environ.get("LOGIN_HEADLESS", "0"))
POST_LOGIN_PAUSE = float(os.environ.get("POLIMI_POST_LOGIN_PAUSE", "2"))
# ---------------------------


def totp_now(secret_base32: str) -> str:
    return pyotp.TOTP(secret_base32).now()


def perform_login(
    base_url: str = BASE_URL,
    username: str = USERNAME,
    password: str = PASSWORD,
    totp_secret: str = TOTP_SECRET,
    headless: bool = HEADLESS,
) -> Dict[str, Any]:
    """
    Executes the full login flow and returns a dictionary containing the outcome
    along with human-readable log messages and the extracted token if available.
    """
    if not username or not password or not totp_secret:
        raise RuntimeError("Missing credentials or TOTP secret. Set POLIMI_USERNAME, POLIMI_PASSWORD, and POLIMI_TOTP_SECRET.")

    logs = []
    result: Dict[str, Any] = {
        "success": False,
        "error": None,
        "token": None,
        "logs": logs,
    }

    def log(message: str) -> None:
        logs.append(message)
        print(message)

    chrome_options = webdriver.ChromeOptions()
    if headless:
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("start-maximized")
    chrome_options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64)")

    driver = None
    try:
        driver = webdriver.Chrome(
            service=ChromeService(ChromeDriverManager().install()),
            options=chrome_options,
        )
        wait = WebDriverWait(driver, 10)
        driver.get(base_url)
        log("Opened login portal.")

        clicked = False
        possible_xpaths = [
            "//a[contains(., 'Accedi come Politecnico') or contains(., 'Accedi come Polimi')]",
            "//button[contains(., 'Accedi come Politecnico')]",
            "//*[contains(text(),'Accedi come Politecnico')]",
        ]
        for xp in possible_xpaths:
            try:
                el = wait.until(EC.element_to_be_clickable((By.XPATH, xp)))
                el.click()
                clicked = True
                log(f"Clicked 'Accedi come Politecnico' using xpath: {xp}")
                break
            except Exception:
                continue

        if not clicked:
            log("Trying fallback selector for 'Politecnico' button.")
            try:
                el = wait.until(
                    EC.element_to_be_clickable(
                        (By.XPATH, "//*[contains(translate(., 'POLITECNICO','politecnico'), 'politecnico')]")
                    )
                )
                el.click()
                clicked = True
                log("Clicked fallback 'Politecnico' element.")
            except Exception as exc:
                raise RuntimeError("Could not find the 'Accedi come Politecnico' button.") from exc

        username_input = None
        password_input = None
        try:
            username_input = wait.until(
                EC.presence_of_element_located(
                    (
                        By.XPATH,
                        "//input[@type='text' and (contains(@name,'user') or contains(@id,'user') or contains(@placeholder,'CID') or contains(@placeholder,'codice') or contains(@placeholder,'Inserisci'))]",
                    )
                )
            )
        except Exception:
            username_input = wait.until(
                EC.presence_of_element_located((By.XPATH, "(//input[@type='text' or not(@type)])[1]"))
            )

        try:
            password_input = wait.until(
                EC.presence_of_element_located(
                    (
                        By.XPATH,
                        "//input[@type='password' and (contains(@name,'pass') or contains(@id,'pass') or contains(@placeholder,'password'))]",
                    )
                )
            )
        except Exception:
            password_input = wait.until(EC.presence_of_element_located((By.XPATH, "(//input[@type='password'])[1]")))

        if not username_input or not password_input:
            raise RuntimeError("Could not auto-detect username/password fields.")

        username_input.clear()
        username_input.send_keys(username)
        password_input.clear()
        password_input.send_keys(password)
        time.sleep(0.2)
        log("Filled credentials.")

        try:
            submit_btn = driver.find_element(By.XPATH, "//button[contains(., 'Accedi')]")
            submit_btn.click()
            log("Clicked credential submit button.")
        except Exception:
            password_input.send_keys(Keys.RETURN)
            log("Pressed Enter to submit credentials.")

        try:
            otp_input = WebDriverWait(driver, 20).until(
                EC.presence_of_element_located(
                    (
                        By.XPATH,
                        "//input[contains(translate(@placeholder,'otp','OTP'),'OTP') "
                        "or contains(translate(@name,'otp','OTP'),'OTP') "
                        "or contains(translate(@id,'otp','OTP'),'OTP')]",
                    )
                )
            )
            log("Found OTP input field.")
        except Exception:
            inputs = driver.find_elements(By.XPATH, "//input[not(@type='hidden') and not(@type='password')]")
            otp_input = None
            for inp in inputs:
                if inp.is_displayed() and inp.get_attribute("value") == "":
                    otp_input = inp
                    log("Using fallback OTP input selection.")
                    break
            if not otp_input:
                raise RuntimeError("Could not locate OTP input field.")

        code = totp_now(totp_secret)
        log("Generated TOTP code.")
        otp_input.clear()
        otp_input.send_keys(code)
        time.sleep(0.2)

        try:
            otp_submit = driver.find_element(
                By.XPATH, "//button[contains(., 'Continua') or contains(., 'Invia') or contains(., 'Conferma') or contains(., 'Accedi')]"
            )
            otp_submit.click()
            log("Clicked OTP submit button.")
        except Exception:
            otp_input.send_keys(Keys.RETURN)
            log("Pressed Enter to submit OTP.")

        time.sleep(1)
        try:
            final_btn = driver.find_element(By.XPATH, "//button[contains(., 'Generate') or contains(., 'Esci')]")
            final_btn.click()
            log("Clicked final post-login button.")

        except Exception as exc:
            log(f"No final button interaction needed: {exc}")
        time.sleep(0.5)
        try:
            token_el = driver.find_element(By.ID, "numToken")
            token_text = token_el.text.strip()
            if token_text:
                result["token"] = token_text
                log(f"Token extracted: {token_text}")
        except Exception as exc:
            log(f"Token extraction failed: {exc}")

        result["success"] = True
        log("Login flow completed successfully.")
    except Exception as exc:
        result["error"] = str(exc)
        log(f"Login flow failed: {exc}")
    finally:
        time.sleep(POST_LOGIN_PAUSE)
        if driver:
            driver.quit()
            log("Browser closed.")

    return result


def main() -> None:
    outcome = perform_login()
    print("Outcome:", "success" if outcome["success"] else "failure")
    if outcome.get("error"):
        print("Error:", outcome["error"])
    if outcome.get("token"):
        print("Token:", outcome["token"])


if __name__ == "__main__":
    main()
