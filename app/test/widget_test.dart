// Smoke test: the app opens on the role-select screen and both roles lead
// somewhere. Deeper testing (upload, approval, quiz flow) needs a live
// backend, so it happens by hand against uvicorn - see BUILD_GUIDE Step 7.

import 'package:flutter_test/flutter_test.dart';

import 'package:quiz_app/main.dart';

void main() {
  testWidgets('Home screen offers both roles', (WidgetTester tester) async {
    await tester.pumpWidget(const QuizApp());

    expect(find.text('Login as Teacher'), findsOneWidget);
    expect(find.text('Login as Student'), findsOneWidget);
  });

  testWidgets('Login as Teacher opens the teacher dashboard', (WidgetTester tester) async {
    await tester.pumpWidget(const QuizApp());
    await tester.tap(find.text('Login as Teacher'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));

    expect(find.text('Upload Lesson'), findsWidgets); // AppBar title + nav label
  });

  testWidgets('Login as Student opens the student flow', (WidgetTester tester) async {
    await tester.pumpWidget(const QuizApp());
    await tester.tap(find.text('Login as Student'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));

    expect(find.text('Who are you?'), findsOneWidget);
  });
}
