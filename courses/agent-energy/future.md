The stages are done when their tests pass. These ideas go past what the tests can check. Each one is a real limit of this project, and a good answer when someone asks "what would you do next?" Pick one, try it, and write down what you measured.

## A second GPU

Your rates come from one GPU. Measure again on another one and check whether the same law holds with different rates. Free places to try: Google Colab and Kaggle notebooks both offer a free GPU for limited hours. Check the current limits first. NVIDIA GPUs report power through `nvidia-smi`, so the same method works.

## Check predictions you did not fit on

Keep some measured tasks aside before you fit, then predict their energy and report the error with a range. This is the honest test of the law.

## Compare with published numbers

The [Intelligence per Watt](https://arxiv.org/abs/2511.07885) study published energy and accuracy for many local models. Check whether your rates predict their numbers for a model you can also run.

## Predict before you run

Choose a new agent design, predict its energy with your calculator, then run it and measure. Report how far off you were. A prediction made before the measurement is worth more than a fit made after.

## A different kind of machine

Apple Silicon Macs report power with `powermetrics`, and some laptops report CPU energy through RAPL on Linux. Find out whether the three rates still separate there.
