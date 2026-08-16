// HTTP client for the FastAPI backend (backend/main.py). One function per
// endpoint, all returning decoded JSON - kept as plain functions rather
// than a class with internal state, since there is no session/auth to
// carry between calls (see CLAUDE.md: plain functions over classes).

import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/foundation.dart' show kIsWeb, defaultTargetPlatform, TargetPlatform;
import 'package:http/http.dart' as http;

/// Base URL for the backend.
///
/// 10.0.2.2 is a special alias the ANDROID EMULATOR provides to reach the
/// host machine's own localhost - it is not a real network address. A
/// physical Android phone cannot use it at all: replace this with the
/// laptop's LAN IP (e.g. http://192.168.1.23:8000) and make sure the phone
/// and laptop are on the same Wi-Fi network. Flutter web talks to
/// 127.0.0.1 directly, because the browser runs on the host machine itself.
String get baseUrl {
  if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
    return 'http://10.0.2.2:8000';
  }
  return 'http://127.0.0.1:8000';
}

class ApiException implements Exception {
  final String message;
  ApiException(this.message);
  @override
  String toString() => message;
}

dynamic _decodeOrThrow(http.Response response) {
  if (response.statusCode >= 200 && response.statusCode < 300) {
    return response.body.isEmpty ? null : jsonDecode(response.body);
  }
  throw ApiException('${response.statusCode}: ${response.body}');
}

// ---------- teacher: upload + generate ----------

Future<Map<String, dynamic>> uploadLesson({
  required String title,
  required String subject,
  required Uint8List fileBytes,
  required String filename,
}) async {
  final request = http.MultipartRequest('POST', Uri.parse('$baseUrl/lessons'))
    ..fields['title'] = title
    ..fields['subject'] = subject
    ..files.add(http.MultipartFile.fromBytes('file', fileBytes, filename: filename));
  final streamed = await request.send();
  final response = await http.Response.fromStream(streamed);
  return _decodeOrThrow(response) as Map<String, dynamic>;
}

Future<Map<String, dynamic>> generateQuestions(int lessonId, {int perTopic = 4, String method = 'llm'}) async {
  final uri = Uri.parse('$baseUrl/lessons/$lessonId/generate?per_topic=$perTopic&method=$method');
  final response = await http.post(uri);
  return _decodeOrThrow(response) as Map<String, dynamic>;
}

// ---------- teacher: approval (the safety gate) ----------

Future<List<dynamic>> getPendingQuestions() async {
  final response = await http.get(Uri.parse('$baseUrl/questions/pending'));
  return _decodeOrThrow(response) as List<dynamic>;
}

Future<Map<String, dynamic>> reviewQuestion(
  int questionId, {
  required String status, // 'approved' or 'rejected'
  String? partition, // 'practice' or 'holdback', required if approved
  String? rejectReason,
  String? editedQuestion,
  List<String>? editedOptions,
  int? editedCorrectIndex,
}) async {
  final body = <String, dynamic>{'status': status};
  if (partition != null) body['partition'] = partition;
  if (rejectReason != null) body['reject_reason'] = rejectReason;
  if (editedQuestion != null) body['question'] = editedQuestion;
  if (editedOptions != null) body['options'] = editedOptions;
  if (editedCorrectIndex != null) body['correct_index'] = editedCorrectIndex;

  final response = await http.post(
    Uri.parse('$baseUrl/questions/$questionId/review'),
    headers: {'Content-Type': 'application/json'},
    body: jsonEncode(body),
  );
  return _decodeOrThrow(response) as Map<String, dynamic>;
}

Future<List<dynamic>> getGenerationStats() async {
  final response = await http.get(Uri.parse('$baseUrl/stats/generation'));
  return _decodeOrThrow(response) as List<dynamic>;
}

// ---------- children ----------

Future<Map<String, dynamic>> createChild(String name, int age) async {
  final response = await http.post(
    Uri.parse('$baseUrl/children'),
    headers: {'Content-Type': 'application/json'},
    body: jsonEncode({'name': name, 'age': age}),
  );
  return _decodeOrThrow(response) as Map<String, dynamic>;
}

Future<List<dynamic>> listChildren() async {
  final response = await http.get(Uri.parse('$baseUrl/children'));
  return _decodeOrThrow(response) as List<dynamic>;
}

/// A teacher's note on a child's progress - never shown to the child.
Future<List<dynamic>> getComments(int childId) async {
  final response = await http.get(Uri.parse('$baseUrl/children/$childId/comments'));
  return _decodeOrThrow(response) as List<dynamic>;
}

Future<Map<String, dynamic>> addComment(int childId, String text) async {
  final response = await http.post(
    Uri.parse('$baseUrl/children/$childId/comments'),
    headers: {'Content-Type': 'application/json'},
    body: jsonEncode({'text': text}),
  );
  return _decodeOrThrow(response) as Map<String, dynamic>;
}

// ---------- child: quiz ----------

/// Returns null when there's nothing new left to serve - either no approved
/// practice questions exist yet, or (see excludeIds) every one of them has
/// already been shown this session. Both are 404s from the backend; the
/// quiz screen tells them apart by whether excludeIds was non-empty.
///
/// lessonId lets the child restrict practice to one subject - see getLessons().
/// The topic within that subject is still chosen adaptively server-side.
///
/// excludeIds is every question id already served this session, so a topic
/// with only one or two approved questions doesn't get re-served verbatim
/// every time the selector revisits it.
Future<Map<String, dynamic>?> nextQuestion(int childId, {int? lessonId, List<int> excludeIds = const []}) async {
  final uri = Uri.parse('$baseUrl/quiz/next/$childId').replace(
    queryParameters: {
      if (lessonId != null) 'lesson_id': '$lessonId',
      if (excludeIds.isNotEmpty) 'exclude': excludeIds.map((id) => '$id').toList(),
    },
  );
  final response = await http.get(uri);
  if (response.statusCode == 404) return null;
  return _decodeOrThrow(response) as Map<String, dynamic>;
}

/// Lessons that have at least one approved practice question - the subjects
/// worth offering a child to pick from.
Future<List<dynamic>> getLessons() async {
  final response = await http.get(Uri.parse('$baseUrl/lessons'));
  return _decodeOrThrow(response) as List<dynamic>;
}

Future<Map<String, dynamic>> submitAnswer({
  required int childId,
  required int questionId,
  required int chosenIndex,
  required double seconds,
}) async {
  final response = await http.post(
    Uri.parse('$baseUrl/answer'),
    headers: {'Content-Type': 'application/json'},
    body: jsonEncode({
      'child_id': childId,
      'question_id': questionId,
      'chosen_index': chosenIndex,
      'seconds': seconds,
    }),
  );
  return _decodeOrThrow(response) as Map<String, dynamic>;
}

// ---------- report ----------

Future<List<dynamic>> getReport(int childId) async {
  final response = await http.get(Uri.parse('$baseUrl/report/$childId'));
  return _decodeOrThrow(response) as List<dynamic>;
}

/// One row per day the child answered anything, newest day first.
Future<List<dynamic>> getDailyReport(int childId) async {
  final response = await http.get(Uri.parse('$baseUrl/report/$childId/daily'));
  return _decodeOrThrow(response) as List<dynamic>;
}

/// One flat table across every child and every subject - the class-wide view.
Future<List<dynamic>> getAllReports() async {
  final response = await http.get(Uri.parse('$baseUrl/reports'));
  return _decodeOrThrow(response) as List<dynamic>;
}
