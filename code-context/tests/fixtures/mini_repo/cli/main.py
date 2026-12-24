from cli.registry import register_command
from auth.session import login


def main():
    register_command("login", login)
    return login("user", "pw")
