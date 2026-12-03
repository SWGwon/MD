// Box vs equal-volume cylinder, both 2 L underfilled (data-taking configuration).
// Inputs {box,cylinder}_underfill2L_{e1mev,cs137_top}.root -> shape_comparison.{png,pdf,json}
#include "compare_shapes.C"

void compare_shapes_underfill2L(const char *result_dir) {
  Shape box{"box_underfill2L", "Box", kAzure + 2, 20, 0.0, 85.0};
  Shape cyl{"cylinder_underfill2L", "Cyl", kOrange + 7, 21, kCylAxisZ, kRin};
  gRmax = 120.0;
  CompareTwo(result_dir, box, cyl,
             {"MD detector response: box vs equal-volume cylinder, 2 L underfill (as in data taking)",
              Form("26.9 L Gd-LS + 2 L air headspace, 1000 mm; tuned optics (R = 0.50, 10000 ph/MeV, PMT corr. "
                   "1.155/0.866).  Box 170 x 170 mm vs cyl. D = %.1f mm.",
                   2 * kRin),
              "shape_comparison", "(box corners reach 120 mm)", true});
}
