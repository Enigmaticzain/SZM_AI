"""SZM Forge GPU-resident tensor environment base.

This class is designed to keep all physics simulation state in GPU memory
to avoid PCIe bus bottlenecks. By holding observations, rewards, actions,
and done flags as contiguous PyTorch tensors on CUDA/MPS, the RL loop
avoids host-device round-trips during massive parallel simulation
(Isaac Lab 3.0-style execution)."""
from abc import ABC, abstractmethod

import torch


class SZMTensorEnv(ABC):
    """Base GPU-resident reinforcement-learning environment.

    Keeps physics state on-device to eliminate PCIe transfer overhead
    during massively parallel rollout collection.
    """

    def __init__(self, num_envs: int = 4096):
        self.num_envs = num_envs
        self.device = torch.device("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
        dimension = 128  # configurable observation dimension
        # Initialize GPU-resident tensors: [num_envs, dimension]
        self.observations = torch.zeros(num_envs, dimension, device=self.device)
        self.rewards = torch.zeros(num_envs, dimension, device=self.device)
        self.actions = torch.zeros(num_envs, dimension, device=self.device)
        self.dones = torch.zeros(num_envs, dimension, device=self.device)

    @abstractmethod
    def reset(self):
        """Reset the environment and return initial observations."""
        ...

    @abstractmethod
    def step(self, actions):
        """Apply actions and return observations, rewards, dones, info."""
        ...

    @abstractmethod
    def _compute_observations(self):
        """Compute observations from current simulation state (GPU-resident)."""
        ...

    @abstractmethod
    def _compute_rewards(self):
        """Compute rewards from current simulation state (GPU-resident)."""
        ...
