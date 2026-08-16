// The very first screen. Two roles, two very different jobs: a teacher
// manages content and reads progress; a student (or a parent standing in
// for one) only ever picks a name and answers questions. Splitting at the
// door means neither screen has to compromise its own audience.

import 'package:flutter/material.dart';

import 'student_home_screen.dart';
import 'teacher_dashboard.dart';

class RoleSelectScreen extends StatelessWidget {
  const RoleSelectScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final isWide = MediaQuery.of(context).size.width > 640;

    return Scaffold(
      backgroundColor: const Color(0xFFF4F6F2),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 820),
            child: Padding(
              padding: const EdgeInsets.all(28),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.auto_stories_rounded, size: 56, color: Color(0xFF1F7A6C)),
                  const SizedBox(height: 14),
                  Text(
                    'Teacher-Approved Quiz System',
                    style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w700),
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Who\'s using the app today?',
                    style: Theme.of(context).textTheme.titleMedium?.copyWith(color: Colors.black54),
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 36),
                  Flex(
                    direction: isWide ? Axis.horizontal : Axis.vertical,
                    children: [
                      Expanded(
                        child: _RoleCard(
                          icon: Icons.school_rounded,
                          title: 'Login as Teacher',
                          subtitle: 'Upload lessons, approve questions,\nreview reports and add notes',
                          color: const Color(0xFF1F7A6C),
                          onTap: () => Navigator.of(context).push(
                            MaterialPageRoute(builder: (_) => const TeacherDashboard()),
                          ),
                        ),
                      ),
                      SizedBox(width: isWide ? 24 : 0, height: isWide ? 0 : 20),
                      Expanded(
                        child: _RoleCard(
                          icon: Icons.emoji_emotions_rounded,
                          title: 'Login as Student',
                          subtitle: 'Pick your name, choose what to\npractise, and start a quiz!',
                          color: const Color(0xFFE07A2B),
                          onTap: () => Navigator.of(context).push(
                            MaterialPageRoute(builder: (_) => const StudentHomeScreen()),
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _RoleCard extends StatelessWidget {
  final IconData icon;
  final String title;
  final String subtitle;
  final Color color;
  final VoidCallback onTap;

  const _RoleCard({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.color,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    return Material(
      color: Colors.white,
      borderRadius: BorderRadius.circular(24),
      elevation: 1,
      child: InkWell(
        borderRadius: BorderRadius.circular(24),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 36, horizontal: 20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 84,
                height: 84,
                decoration: BoxDecoration(color: color.withValues(alpha: 0.12), shape: BoxShape.circle),
                child: Icon(icon, size: 44, color: color),
              ),
              const SizedBox(height: 18),
              Text(title, style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700, color: color)),
              const SizedBox(height: 8),
              Text(
                subtitle,
                textAlign: TextAlign.center,
                style: const TextStyle(fontSize: 13.5, color: Colors.black54, height: 1.4),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
