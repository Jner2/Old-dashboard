from riverlevel import create_app

app = create_app()

if __name__ == "__main__":
    # IMPORTANT: no auto-reloader to avoid duplicate threads later
    app.run(host="0.0.0.0", port=8000, threaded=True, use_reloader=False)
