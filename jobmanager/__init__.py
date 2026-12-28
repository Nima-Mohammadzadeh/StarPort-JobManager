"""The app's smaller modules: rules and helpers that keep no files of their own.

app.py, config.py, db.py and the tools people run by hand stay in the top folder: the updater and the launchers
look for them there, and config.py finds the database and serial registry from the folder it sits in.
"""
