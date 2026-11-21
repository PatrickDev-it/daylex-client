"""Case-file limits shared with the generated desktop protocol."""
# One file of the case file, sent in chunks and kept on disk: a scanned court file of 10,000 pages and more.
MAX_FILE_BYTES = 2 * 1024**3
# One file sent whole, base64 inside a JSON body: the upload route of the apps already installed, and a run's files.
MAX_INLINE_FILE_BYTES = 64 * 1024**2
# One chunk of an upload, the most of it the server holds in memory at once.
UPLOAD_CHUNK_BYTES = 8 * 1024**2
MAX_DOCS = 300
