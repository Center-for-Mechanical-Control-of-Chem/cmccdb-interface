import flask
import json


def render_results(result_json:'str|dict'):
    if isinstance(result_json, str):
        result_json = json.loads(result_json)
    flask.session.pop('dev_search_filters', None)
    flask.session['cached_search_results'] = result_json
    return flask.redirect('/display-results')

def cached_search_results():
    from cmccdb_interface.client.search import cached_search_results as read_results
    return read_results()


def test_query():
    """Run the native probe without storing serialized reactions in the session."""
    from cmccdb_interface.database import query

    filters = {
        "Conditions": {"Mechanochemistry": {"Type": {"allowedValues": 3}}},
        "OutcomesList": [{"ProductsList": [{"MeasurementsList": [
            {"Type": {"allowedValues": 3}, "Percentage": {"Value": ">70"}}
        ]}]}],
    }
    # The tunnel only checks the redirect. Execute the query here so a broken
    # SQL predicate fails the probe even when no browser follows the redirect.
    query.run_query(query.AdvancedSearchQuery.from_json(filters), limit=1, prep_json=True)
    flask.session.pop("cached_search_results", None)
    flask.session["dev_search_filters"] = filters
    return flask.redirect("/display-results")
