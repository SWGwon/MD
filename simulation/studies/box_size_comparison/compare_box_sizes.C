// Baseline 170 x 170 x 1000 mm box vs enlarged 300 x 300 x 1000 mm box.
// Inputs {box,box300}_{e1mev,cs137_top}.root -> size_comparison.{png,pdf,json}
#include "../cylinder_shape_comparison/compare_shapes.C"

void compare_box_sizes(const char *result_dir) {
  Shape small{"box", "170", kAzure + 2, 20, 0.0, 85.0};
  Shape large{"box300", "300", kGreen + 2, 21, 0.0, 150.0};
  gRmax = 220.0;
  CompareTwo(result_dir, small, large,
             {"MD detector response: 170 x 170 vs 300 x 300 mm box (both 1000 mm long)",
              "Volume 28.9 L vs 90.0 L; same 143 mm apertures and one H6527 per end; paper-tuned optics "
              "(R = 0.50, 10000 ph/MeV, PMT corr. 1.155/0.866).",
              "size_comparison", "(corners: 170 box 120 mm, 300 box 212 mm)"});
}
