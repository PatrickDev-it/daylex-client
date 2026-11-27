import 'dart:async';
import 'dart:io';

import 'package:embedded_browser/embedded_browser.dart' show PageFile;

/// Writes [file] (a page, as `pageFile` makes it: rfc/052 §7) where the chat sends it from, as a file dropped on the
/// window: a folder of its own in the system's temporary folder, so the name stays the page's. Returns its path. The
/// chat reads it when it is sent; the folders of pages kept longer ago than [keptPagesFor] go, once a run, after this
/// one is written: the user never waits on the sweep.
Future<String> savePageFile(PageFile file) async {
  final root = Directory.systemTemp;
  final dir = await root.createTemp(_pagePrefix);
  final saved = File('${dir.path}${Platform.pathSeparator}${file.name}');
  await saved.writeAsBytes(file.bytes, flush: true);
  if (!_swept) {
    _swept = true;
    unawaited(sweepPageFiles(root, DateTime.now().subtract(keptPagesFor)));
  }
  return saved.path;
}

/// How long a page kept for the chat waits on disk for the chat to be sent.
const keptPagesFor = Duration(days: 7);

const _pagePrefix = 'daylex-page-';
var _swept = false;

/// Deletes the folders [savePageFile] made in [temp] that were last changed before [before]; one that cannot go
/// now is left for the next run.
Future<void> sweepPageFiles(Directory temp, DateTime before) async {
  try {
    await for (final entry in temp.list(followLinks: false)) {
      if (entry is! Directory || !entry.path.split(RegExp(r'[\\/]')).last.startsWith(_pagePrefix)) continue;
      try {
        if ((await entry.stat()).modified.isBefore(before)) await entry.delete(recursive: true);
      } on FileSystemException {
        // In use, or no longer there.
      }
    }
  } on FileSystemException {
    // The temporary folder cannot be listed: nothing to sweep.
  }
}
