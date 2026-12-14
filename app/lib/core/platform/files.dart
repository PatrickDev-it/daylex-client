import 'dart:io';

import 'package:url_launcher/url_launcher.dart';

/// Opens [path] in the system's default app, through the system's own call
/// (ShellExecute, NSWorkspace, xdg-open) rather than spawning `cmd` or `open`.
Future<void> openFile(String path) async {
  await launchUrl(Uri.file(path));
}

/// Shows [path] in the file manager: selected in Explorer on Windows, its
/// folder elsewhere.
Future<void> revealFile(String path) async {
  if (Platform.isWindows) {
    await Process.run('explorer', ['/select,', path]);
  } else {
    await launchUrl(Uri.directory(File(path).parent.path));
  }
}

/// [path], or the first of `name (2).ext`, `name (3).ext`… that names nothing yet: a file is never written over unless
/// the user chose to replace it.
String freePath(String path) {
  bool free(String p) => FileSystemEntity.typeSync(p, followLinks: false) == FileSystemEntityType.notFound;
  if (free(path)) return path;
  final slash = path.lastIndexOf(RegExp(r'[\\/]'));
  final dot = path.lastIndexOf('.');
  final (stem, extension) = dot > slash + 1 ? (path.substring(0, dot), path.substring(dot)) : (path, '');
  for (var n = 2; ; n++) {
    final candidate = '$stem ($n)$extension';
    if (free(candidate)) return candidate;
  }
}
