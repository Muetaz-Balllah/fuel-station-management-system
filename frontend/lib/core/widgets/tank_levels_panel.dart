import 'package:flutter/material.dart';
import 'package:frontend/core/theming/app_colors.dart';
import 'package:frontend/features/shifts/logic/reconcile.dart';
import 'package:go_router/go_router.dart';

class TankLevelItem {
  const TankLevelItem({
    required this.name,
    required this.productName,
    required this.percent,
    required this.currentLiters,
    required this.capacityLiters,
  });

  final String name;
  final String productName;
  final int percent;
  final String currentLiters;
  final String capacityLiters;
}

class TankLevelsPanel extends StatelessWidget {
  const TankLevelsPanel({
    super.key,
    required this.tanks,
    this.showDetailsLink = true,
  });

  final List<TankLevelItem> tanks;
  final bool showDetailsLink;

  @override
  Widget build(BuildContext context) {
    return Container(
      key: const Key('tank-levels-panel'),
      padding: const EdgeInsets.fromLTRB(20, 20, 20, 8),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.outlineVariant),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Text(
            'مستويات الخزانات',
            style: TextStyle(
              fontWeight: FontWeight.w700,
              fontSize: 18,
              color: AppColors.primary,
            ),
          ),
          const SizedBox(height: 16),
          if (tanks.isEmpty)
            const Text(
              'لا توجد خزانات مسجلة.',
              style: TextStyle(color: AppColors.onSurfaceVariant),
            )
          else
            for (final tank in tanks) TankLevelLine(tank: tank),
          if (showDetailsLink) ...[
            const Divider(),
            TextButton(
              onPressed: () => GoRouter.maybeOf(context)?.go('/manager/assets'),
              child: const Text('عرض كافة التفاصيل الفنية'),
            ),
          ] else
            const SizedBox(height: 8),
        ],
      ),
    );
  }
}

class TankLevelLine extends StatelessWidget {
  const TankLevelLine({super.key, required this.tank});

  final TankLevelItem tank;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  '${tank.productName} - ${tank.name}',
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
              ),
              Text(
                '${wholeTankLiters(tank.currentLiters)} / ${wholeTankLiters(tank.capacityLiters)} لتر',
                style: const TextStyle(
                  fontSize: 12,
                  color: AppColors.onSurfaceVariant,
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          ClipRRect(
            borderRadius: BorderRadius.circular(99),
            child: LinearProgressIndicator(
              minHeight: 10,
              value: (tank.percent / 100).clamp(0, 1),
              color: tankFillColor(tank.percent),
              backgroundColor: const Color(0xFFDEE8FF),
            ),
          ),
        ],
      ),
    );
  }
}

String wholeTankLiters(String raw) {
  final trimmed = raw.endsWith('.000') ? raw.substring(0, raw.length - 4) : raw;
  return groupThousands(trimmed.isEmpty ? '0' : trimmed);
}

Color tankFillColor(int percent) {
  if (percent <= 15) {
    return AppColors.error;
  }
  if (percent < 40) {
    return const Color(0xFFFFB693);
  }
  if (percent < 75) {
    return AppColors.success;
  }
  return AppColors.primary;
}
