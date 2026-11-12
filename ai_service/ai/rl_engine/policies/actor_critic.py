"""SZM Actor-Critic brain for Domain 400 RL."""
import torch
import torch.nn as nn


class SZMActorCritic(nn.Module):
    """Shared MLP + Actor / Critic heads.

    Keeps motor commands bounded by Tanh; critic estimates expected
    future return (single scalar) for value-based updates."""

    def __init__(self, obs_dim: int = 4, action_dim: int = 1):
        super().__init__()
        # Shared MLP backbone
        self.shared = nn.Sequential(
            nn.Linear(obs_dim, 64),
            nn.ReLU(),
            nn.Linear(64, 64),
            nn.ReLU(),
        )
        # Actor head — bounded motor commands
        self.actor = nn.Sequential(
            nn.Linear(64, action_dim),
            nn.Tanh(),
        )
        # Critic head — expected future return
        self.critic = nn.Linear(64, 1)

    def forward(self, obs: torch.Tensor):
        """Return (actions, values) for input observations.

        Parameters
        ----------
        obs : torch.Tensor  shape [..., obs_dim]

        Returns
        -------
        actions : torch.Tensor  shape [..., action_dim]  (Tanh-bound, -1..1)
        values  : torch.Tensor  shape [..., 1]
        """
        x = self.shared(obs)
        actions = self.actor(x)
        values = self.critic(x)
        return actions, values