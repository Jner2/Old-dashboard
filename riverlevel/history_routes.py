from pathlib import Path

from flask import Blueprint, render_template
from flask_login import login_required

from .db import connect

history_bp = Blueprint('history', __name__)
DB_PATH = str(Path(__file__).resolve().parents[1] / 'data' / 'river.db')


def _display_state(state: str) -> str:
    if state in ('WARNING', 'CRITICAL', 'NORMAL'):
        return state
    return 'NORMAL'


@history_bp.route('/history')
@login_required
def history_page():
    conn = connect(DB_PATH)
    try:
        rows = conn.execute(
            '''
            SELECT detected_at, river_level_m, state, source, raw_label
            FROM detections
            ORDER BY id DESC
            LIMIT 200
            '''
        ).fetchall()
        detections = []
        for r in rows:
            item = dict(r)
            item['display_state'] = _display_state(item.get('state'))
            detections.append(item)
    finally:
        conn.close()
    return render_template('history.html', detections=detections)
