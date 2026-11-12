import 'package:flutter/widgets.dart';

import 'app_localizations.dart';

export 'app_localizations.dart';

/// Every text the app shows lives in `app_it.arb` (the template: Italian is the primary language) and
/// `app_en.arb`; `flutter gen-l10n` turns them into [AppLocalizations].
extension L10nOf on BuildContext {
  AppLocalizations get l10n => AppLocalizations.of(this);
}
