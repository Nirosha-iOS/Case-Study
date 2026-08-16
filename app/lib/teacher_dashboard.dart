// The teacher's home base: upload lessons, approve questions, review
// reports. One Scaffold, one AppBar, a bottom nav switching between them.
//
// Deliberately NOT an IndexedStack: each tab is rebuilt fresh every time it
// is selected, so switching to Approve after generating new questions (or
// to Reports after a child just finished a quiz) always shows current data
// instead of whatever was fetched the first time the tab was built.

import 'package:flutter/material.dart';

import 'approval_screen.dart';
import 'report_screen.dart';
import 'upload_screen.dart';

class TeacherDashboard extends StatefulWidget {
  const TeacherDashboard({super.key});

  @override
  State<TeacherDashboard> createState() => _TeacherDashboardState();
}

class _TeacherDashboardState extends State<TeacherDashboard> {
  int _index = 0;

  static const _titles = ['Upload Lesson', 'Approve Questions', 'Progress Reports'];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(_titles[_index])),
      body: switch (_index) {
        0 => UploadScreen(onReviewNow: () => setState(() => _index = 1)),
        1 => const ApprovalScreen(),
        _ => const ReportScreen(),
      },
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (i) => setState(() => _index = i),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.upload_file_outlined), selectedIcon: Icon(Icons.upload_file), label: 'Upload'),
          NavigationDestination(icon: Icon(Icons.fact_check_outlined), selectedIcon: Icon(Icons.fact_check), label: 'Approve'),
          NavigationDestination(icon: Icon(Icons.bar_chart_outlined), selectedIcon: Icon(Icons.bar_chart), label: 'Reports'),
        ],
      ),
    );
  }
}
