import 'package:flutter/material.dart';

class AppColors {
  // Teacher (professional) palette
  static const Color teacherPrimary = Color(0xFF1F7A6C);
  static const Color teacherAccent = Color(0xFF165E4F);

  // Kids (playful) palette
  static const Color kidPrimary = Color(0xFFE07A2B);
  static const Color kidAccent = Color(0xFF6B5FA8);

  // Neutrals
  static const Color bgLight = Color(0xFFF4F6F2);
  static const Color cardBg = Color(0xFFFFFFFF);
}

class AppTheme {
  // Base app theme (teacher-oriented neutral default)
  static ThemeData appTheme() {
    return ThemeData(
      useMaterial3: true,
      colorScheme: ColorScheme.fromSeed(seedColor: AppColors.teacherPrimary),
      scaffoldBackgroundColor: AppColors.bgLight,
      cardTheme: const CardThemeData(elevation: 1, shape: RoundedRectangleBorder(borderRadius: BorderRadius.all(Radius.circular(12)))),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 20)),
      ),
    );
  }

  // Optional: a quick kids theme the app can use on student-facing screens.
  static ThemeData kidsTheme() {
    return ThemeData(
      useMaterial3: true,
      colorScheme: ColorScheme.fromSeed(seedColor: AppColors.kidPrimary, brightness: Brightness.light),
      scaffoldBackgroundColor: const Color(0xFFFBF6EF),
      textTheme: const TextTheme(
        titleLarge: TextStyle(fontWeight: FontWeight.w800),
      ),
    );
  }
}
