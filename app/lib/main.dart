// Entry point. The app opens on a role choice, not a menu of screens - a
// teacher and a student want completely different things from this app and
// should never have to see each other's controls.

import 'package:flutter/material.dart';

import 'role_select_screen.dart';
import 'theme.dart';

void main() {
  runApp(const QuizApp());
}

class QuizApp extends StatelessWidget {
  const QuizApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Teacher-Approved Quiz System',
      theme: AppTheme.appTheme(),
      home: const RoleSelectScreen(),
    );
  }
}
