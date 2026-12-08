"""Ideas from the numbers (#/app/studio, Analytics, Google search).

``GET /api/ideas/stats`` turns the acting client's own statistics (Search Console,
visits, speed checks) into content ideas that each name the number behind them. Scope
comes from the signed session. When nothing has been collected, ``has_data`` is False
and the browser shows labelled sample ideas instead; samples never come from here.
"""

from flask import Blueprint, jsonify

import recommendations as recommendations_service
from web_auth import current_org, login_required

bp = Blueprint("ideas", __name__)


@bp.route("/api/ideas/stats", methods=["GET"])
@login_required
def stat_ideas():
    return jsonify(recommendations_service.stat_ideas(current_org()))


def register(app):
    app.register_blueprint(bp)
