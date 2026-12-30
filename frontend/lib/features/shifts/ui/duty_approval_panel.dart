import 'package:flutter/material.dart';
import 'package:frontend/core/theming/app_colors.dart';
import 'package:frontend/core/widgets/dispose_controllers.dart';
import 'package:frontend/features/shifts/data/models/shift_models.dart';
import 'package:frontend/features/shifts/ui/duty_audit_dialog.dart';
import 'package:frontend/features/shifts/ui/duty_close_review.dart';
import 'package:frontend/features/shifts/ui/duty_manager_close_dialog.dart';
import 'package:frontend/features/shifts/ui/meter_edit_dialog.dart';

typedef DutyAction = Future<String?> Function(String dutyId);
typedef DutyRejectAction =
    Future<String?> Function(String dutyId, String reason);
typedef DutyMeterAction =
    Future<String?> Function(String dutyId, String reason, List<Map<String, String>> lines);
typedef DutyCloseAction = Future<String?> Function(
  String dutyId,
  List<Map<String, String>> lines,
  String cash,
);

class DutyApprovalPanel extends StatelessWidget {
  const DutyApprovalPanel({
    super.key,
    required this.duties,
    required this.onApprove,
    required this.onReject,
    this.onVoid,
    this.onAdjustMeters,
    this.onClose,
    this.title = 'اعتماد إغلاق الورديات',
    this.subtitle =
        'تُعرض هنا قراءات العدادات والمبيعات كما أرسلها المشغّل — راجعها ثم اعتمد أو ارفض دون إدخال يدوي.',
    this.emptyMessage =
        'لا توجد سجلات إغلاق أو اعتمادات لهذا اليوم. انتقل لتاريخ آخر أو انتظر إرسال المشغّلين لمحاضرهم.',
    this.pendingHeading = 'بانتظار اعتماد المشرف',
    this.othersHeading = 'ورديات أخرى في هذه الجلسة',
    this.showTitle = true,
  });

  final List<DutyRecord> duties;
  final DutyAction onApprove;
  final DutyRejectAction onReject;
  final DutyRejectAction? onVoid;
  final DutyMeterAction? onAdjustMeters;
  final DutyCloseAction? onClose;
  final String title;
  final String subtitle;
  final String emptyMessage;
  final String pendingHeading;
  final String othersHeading;
  final bool showTitle;

  @override
  Widget build(BuildContext context) {
    final pending = duties
        .where((item) => item.status == 'pending_approval')
        .toList();
    final open = duties.where((item) => item.canClose).toList();
    final others = duties
        .where((item) => item.status != 'pending_approval' && !item.canClose)
        .toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (showTitle) ...[
          Text(
            title,
            style: const TextStyle(
              fontSize: 18,
              fontWeight: FontWeight.w700,
              color: AppColors.primary,
            ),
          ),
          const SizedBox(height: 4),
        ],
        Text(
          subtitle,
          style: const TextStyle(
            fontSize: 12,
            color: AppColors.onSurfaceVariant,
            height: 1.5,
          ),
        ),
        const SizedBox(height: 12),
        if (duties.isEmpty)
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: AppColors.outlineVariant),
            ),
            child: Text(
              emptyMessage,
              style: const TextStyle(color: AppColors.onSurfaceVariant, height: 1.5),
            ),
          ),
        if (open.isNotEmpty) ...[
          const Text(
            'ورديات مفتوحة بانتظار الإغلاق',
            style: TextStyle(
              fontWeight: FontWeight.w700,
              color: AppColors.error,
            ),
          ),
          const SizedBox(height: 8),
          for (final duty in open)
            DutyApprovalCard(
              duty: duty,
              onApprove: onApprove,
              onReject: onReject,
              onVoid: onVoid,
              onAdjustMeters: onAdjustMeters,
              onClose: onClose,
            ),
        ],
        if (pending.isNotEmpty) ...[
          Text(
            pendingHeading,
            style: const TextStyle(
              fontWeight: FontWeight.w700,
              color: AppColors.warning,
            ),
          ),
          const SizedBox(height: 8),
          for (final duty in pending)
            DutyApprovalCard(
              duty: duty,
              onApprove: onApprove,
              onReject: onReject,
              onVoid: onVoid,
              onAdjustMeters: onAdjustMeters,
              onClose: onClose,
            ),
        ],
        if (others.isNotEmpty) ...[
          const SizedBox(height: 8),
          Text(
            othersHeading,
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 8),
          for (final duty in others)
            DutyApprovalCard(
              duty: duty,
              onApprove: onApprove,
              onReject: onReject,
              onVoid: onVoid,
              onAdjustMeters: onAdjustMeters,
              onClose: onClose,
              compact: true,
            ),
        ],
      ],
    );
  }
}

class DutyApprovalCard extends StatelessWidget {
  const DutyApprovalCard({
    super.key,
    required this.duty,
    required this.onApprove,
    required this.onReject,
    this.onVoid,
    this.onAdjustMeters,
    this.onClose,
    this.compact = false,
  });

  final DutyRecord duty;
  final DutyAction onApprove;
  final DutyRejectAction onReject;
  final DutyRejectAction? onVoid;
  final DutyMeterAction? onAdjustMeters;
  final DutyCloseAction? onClose;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final pending = duty.status == 'pending_approval';
    final closable = duty.canClose && onClose != null;
    final started = duty.openedOnLabel ??
        [
          if (duty.businessDate.isNotEmpty) duty.businessDate,
          if ((duty.openedAtLabel ?? '').isNotEmpty) duty.openedAtLabel!,
        ].join(' ');
    return Material(
      color: Colors.transparent,
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => showDutyAuditDialog(context, duty),
        child: Container(
          margin: const EdgeInsets.only(bottom: 12),
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(
              color: pending
                  ? const Color(0xFFFDBA74)
                  : AppColors.outlineVariant,
              width: pending ? 2 : 1,
            ),
            boxShadow: pending
                ? const [
                    BoxShadow(
                      color: Color(0x12000000),
                      blurRadius: 12,
                      offset: Offset(0, 4),
                    ),
                  ]
                : null,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      '${duty.fullName} • ${duty.employeeCode}',
                      style: const TextStyle(
                        fontWeight: FontWeight.w800,
                        fontSize: 15,
                      ),
                    ),
                  ),
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 4,
                    ),
                    decoration: BoxDecoration(
                      color: pending
                          ? const Color(0xFFFFFBEB)
                          : const Color(0xFFF8FAFC),
                      borderRadius: BorderRadius.circular(99),
                    ),
                    child: Text(
                      duty.statusLabel,
                      style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w700,
                        color: pending
                            ? AppColors.warning
                            : AppColors.onSurfaceVariant,
                      ),
                    ),
                  ),
                ],
              ),
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  [
                    if (duty.businessDate.isNotEmpty) 'تاريخ الوردية: ${duty.businessDate}',
                    if (started.isNotEmpty) 'بدء العهدة: $started',
                    if ((duty.templateName ?? '').isNotEmpty) duty.templateName!,
                  ].join(' • '),
                  style: const TextStyle(
                    fontSize: 12,
                    color: AppColors.onSurfaceVariant,
                    height: 1.4,
                  ),
                ),
              ),
              if (!compact || pending || closable) ...[
                const SizedBox(height: 12),
                DutyCloseReviewBody(duty: duty),
              ] else
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(
                    '${duty.liters ?? '—'} لتر • ${duty.varianceLabel ?? '—'}',
                  ),
                ),
              if (duty.meterAdjusted && compact)
                const Padding(
                  padding: EdgeInsets.only(top: 8),
                  child: Text(
                    'تم تعديل عداد المسدس — افتح المحضر لرؤية القراءة السابقة والسبب',
                    style: TextStyle(fontWeight: FontWeight.w700, color: Color(0xFFB45309)),
                  ),
                ),
              if (closable) ...[
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    FilledButton.icon(
                      key: Key('duty-close-${duty.id}'),
                      onPressed: () => _close(context),
                      icon: const Icon(Icons.lock_outline, size: 18),
                      label: const Text('إغلاق وإدخال البيانات'),
                    ),
                    if (onAdjustMeters != null)
                      OutlinedButton.icon(
                        onPressed: () => _adjust(context),
                        icon: const Icon(Icons.speed, size: 18),
                        label: const Text('تعديل العداد'),
                      ),
                    if (onVoid != null)
                      OutlinedButton.icon(
                        key: Key('duty-void-${duty.id}'),
                        onPressed: () => _void(context),
                        icon: const Icon(Icons.block, size: 18),
                        label: const Text('رفض وإلغاء الوردية'),
                      ),
                  ],
                ),
              ],
              if (pending) ...[
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    FilledButton.icon(
                      key: Key('duty-approve-${duty.id}'),
                      onPressed: () => _approve(context),
                      icon: const Icon(Icons.verified_outlined, size: 18),
                      label: const Text('اعتماد المحضر'),
                    ),
                    if (onAdjustMeters != null)
                      OutlinedButton.icon(
                        onPressed: () => _adjust(context),
                        icon: const Icon(Icons.speed, size: 18),
                        label: const Text('تعديل العداد'),
                      ),
                    OutlinedButton.icon(
                      key: Key('duty-reject-${duty.id}'),
                      onPressed: () => _reject(context),
                      icon: const Icon(Icons.highlight_off_outlined, size: 18),
                      label: const Text('رفض وإرجاع للمشغّل'),
                    ),
                    if (onVoid != null)
                      OutlinedButton.icon(
                        key: Key('duty-void-${duty.id}'),
                        onPressed: () => _void(context),
                        icon: const Icon(Icons.block, size: 18),
                        label: const Text('رفض وإلغاء الوردية'),
                      ),
                  ],
                ),
              ],
              if (!pending && !closable)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(
                    'اضغط على البطاقة لعرض المحضر الكامل',
                    style: TextStyle(
                      fontSize: 11,
                      color: AppColors.onSurfaceVariant.withValues(alpha: 0.9),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _close(BuildContext context) async {
    if (onClose == null) {
      return;
    }
    final request = await showManagerCloseDialog(context, duty: duty);
    if (request == null || !context.mounted) {
      return;
    }
    final message = await onClose!(duty.id, request.lines, request.cash);
    if (message != null && context.mounted) {
      await showDutyActionErrorDialog(context, message);
    }
  }

  Future<void> _approve(BuildContext context) async {
    final message = await onApprove(duty.id);
    if (message != null && context.mounted) {
      await showDutyActionErrorDialog(context, message);
    }
  }

  Future<void> _adjust(BuildContext context) async {
    final request = await showMeterEditDialog(context, lines: duty.lines, adjustments: duty.meterAdjustments);
    if (request == null || !context.mounted || onAdjustMeters == null) {
      return;
    }
    final message = await onAdjustMeters!(duty.id, request.reason, request.lines);
    if (message != null && context.mounted) {
      await showDutyActionErrorDialog(context, message);
    }
  }

  Future<void> _reject(BuildContext context) async {
    final reason = TextEditingController();
    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return DisposeControllers(
          controllers: [reason],
          child: AlertDialog(
            title: const Text('رفض الوردية'),
            content: TextField(
              controller: reason,
              decoration: const InputDecoration(labelText: 'سبب الرفض'),
              maxLines: 3,
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext),
                child: const Text('إلغاء'),
              ),
              FilledButton(
                onPressed: () async {
                  final message = await onReject(duty.id, reason.text);
                  if (!dialogContext.mounted) {
                    return;
                  }
                  Navigator.pop(dialogContext);
                  if (message != null && context.mounted) {
                    await showDutyActionErrorDialog(context, message);
                  }
                },
                child: const Text('رفض'),
              ),
            ],
          ),
        );
      },
    );
  }

  Future<void> _void(BuildContext context) async {
    if (onVoid == null) {
      return;
    }
    final reason = TextEditingController();
    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return DisposeControllers(
          controllers: [reason],
          child: AlertDialog(
            title: const Text('رفض الوردية دون احتساب'),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Text(
                  'ستُغلق هذه الوردية ولن تُحتسب قراءاتها أو مبيعاتها أو عهدتها. تعامل كأنها لم تكن، ويمكن فتح وردية جديدة بعدها.',
                  style: TextStyle(height: 1.5),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: reason,
                  decoration: const InputDecoration(labelText: 'سبب الإلغاء'),
                  maxLines: 3,
                ),
              ],
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext),
                child: const Text('تراجع'),
              ),
              FilledButton(
                onPressed: () async {
                  final message = await onVoid!(duty.id, reason.text);
                  if (!dialogContext.mounted) {
                    return;
                  }
                  Navigator.pop(dialogContext);
                  if (message != null && context.mounted) {
                    await showDutyActionErrorDialog(context, message);
                  }
                },
                child: const Text('رفض وإلغاء'),
              ),
            ],
          ),
        );
      },
    );
  }
}
