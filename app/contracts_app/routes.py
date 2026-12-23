"""URLと画面の対応付け。"""

from flask import Blueprint, redirect, render_template, url_for

bp = Blueprint("contracts", __name__)


@bp.get("/")
def index():
    return redirect(url_for("contracts.list_contracts"))


@bp.get("/contracts")
def list_contracts():
    return render_template("list.html")
